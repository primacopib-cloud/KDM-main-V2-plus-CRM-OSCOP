"""LOLODRIVE by O'SCOP — Logistics / POS / KPI dashboard routes (split from routes_lolodrive_oscoop.py)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Query, status
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import os
import uuid
import logging

from brevo_service import notify_order_ready
from lolodrive_models import (
    PASS_PRICE_CENTS, PASS_UC, PASS_DAYS, RECHARGE_PACKS, DEFAULT_LOGISTICS_CONFIG,
    CatalogType, FulfillmentType, OrderStatus, EventType, StatusUpdate,
)
from lolodrive_helpers import (
    get_current_user, require_admin, require_roles, get_or_create_wallet, is_pass_active,
    cents_to_uc, logistics_config, quote_cart, ensure_customer, emit_crm_event,
)

logger = logging.getLogger(__name__)

lolodrive_pos_router = APIRouter(prefix="/api/lolodrive", tags=["LOLODRIVE by O'SCOP"])

db = None

def set_lolodrive_pos_database(database):
    global db
    db = database

# =======================
# Logistics / POS
# =======================

@lolodrive_pos_router.get("/logistics/config")
async def get_logistics_config():
    return await logistics_config()

@lolodrive_pos_router.get("/logistics/zones")
async def get_delivery_zones():
    zones = await db.lolodrive_delivery_zones.find({}, {"_id": 0}).sort("name", 1).to_list(100)
    return {"zones": zones}

@lolodrive_pos_router.get("/pos/orders")
async def pos_orders(status_filter: Optional[OrderStatus] = Query(None, alias="status"), lolo_point_code: Optional[str] = None, territory: Optional[str] = None, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    query: Dict[str, Any] = {}
    # Compte affilié à un relais (gérant ou opérateur) → uniquement les commandes de SON relais
    affiliated = await db.lolodrive_points.find_one({"manager_user_id": user["id"]}, {"_id": 0, "id": 1})
    if not affiliated:
        u = await db.users.find_one(
            {"id": user["id"], "role": "OPERATEUR_POS", "is_archived": {"$ne": True}},
            {"_id": 0, "pos_point_id": 1})
        if u and u.get("pos_point_id"):
            affiliated = {"id": u["pos_point_id"]}
    if affiliated:
        query["$or"] = [{"lolo_point_id": affiliated["id"]}, {"reference_point_id": affiliated["id"]}]
    if status_filter:
        query["status"] = status_filter.value
    if lolo_point_code:
        point = await db.lolodrive_points.find_one({"code": lolo_point_code})
        pid = point.get("id") if point else "__missing__"
        query["$or"] = [{"lolo_point_id": pid}, {"reference_point_id": pid}]
    if territory:
        terr_points = await db.lolodrive_points.find({"territory": territory.upper()}, {"_id": 0, "id": 1}).to_list(200)
        ids = [p["id"] for p in terr_points]
        query["lolo_point_id"] = {"$in": ids} if ids else "__missing__"
    orders = await db.lolodrive_orders.find(query, {"_id": 0}).sort("created_at", -1).limit(200).to_list(200)
    return {"orders": orders}

async def _apply_drive_stock(order_id: str):
    """Décrémente le stock des produits d'une commande Drive au retrait (une seule fois)."""
    order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
    if not order or order.get("channel") == "COUNTER" or order.get("stock_applied"):
        return
    from pymongo import ReturnDocument
    from routes_relay_products import log_stock_movement
    point_code = None
    if order.get("lolo_point_id"):
        pt = await db.lolodrive_points.find_one({"id": order["lolo_point_id"]}, {"_id": 0, "code": 1})
        point_code = (pt or {}).get("code")
    for l in order.get("items", []):
        res = await db.lolodrive_products.find_one_and_update(
            {"sku": l["sku"], "stock_qty": {"$ne": None}},
            [{"$set": {"stock_qty": {"$max": [0, {"$subtract": [{"$ifNull": ["$stock_qty", 0]}, l.get("qty", 0)]}]}}}],
            return_document=ReturnDocument.AFTER, projection={"_id": 0, "stock_qty": 1})
        if res is not None:
            await log_stock_movement(l["sku"], l.get("name", l["sku"]), "DRIVE", -l.get("qty", 0),
                                     res["stock_qty"], point_code, order.get("order_number"))
    await db.lolodrive_orders.update_one({"id": order_id}, {"$set": {"stock_applied": True}})


@lolodrive_pos_router.get("/pos/orders/{order_id}/detail")
async def pos_order_detail(order_id: str, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    """Détail complet d'une commande pour la fenêtre de préparation (articles, client, créneau)."""
    order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    customer = None
    if order.get("user_id"):
        u = await db.users.find_one({"id": order["user_id"]},
                                    {"_id": 0, "contact_name": 1, "email": 1, "phone": 1})
        if u:
            customer = {"name": u.get("contact_name"), "email": u.get("email"), "phone": u.get("phone")}
    point = None
    if order.get("lolo_point_id"):
        pt = await db.lolodrive_points.find_one({"id": order["lolo_point_id"]}, {"_id": 0, "name": 1, "code": 1})
        if pt:
            point = f"{pt.get('name')} ({pt.get('code')})"
    return {"order": order, "customer": customer, "point": point}


async def _refund_no_pickup_penalty(order_id: str):
    """Recrédite la pénalité de non-retrait au client quand le retrait est finalement confirmé."""
    now = datetime.utcnow()
    order = await db.lolodrive_orders.find_one_and_update(
        {"id": order_id, "no_pickup_penalty_debited": True, "no_pickup_penalty_refunded": {"$ne": True}},
        {"$set": {"no_pickup_penalty_refunded": True, "no_pickup_penalty_refunded_at": now}})
    if not order:
        return
    penalty = order.get("no_pickup_penalty_uc") or 0
    wallet = await db.lolodrive_wallets.find_one({"user_id": order.get("user_id")})
    if penalty <= 0 or not wallet:
        return
    num = order.get("order_number")
    await db.lolodrive_wallets.update_one(
        {"id": wallet["id"]}, {"$inc": {"balance_uc": penalty}, "$set": {"updated_at": now}})
    await db.lolodrive_wallet_ledger.insert_one({
        "id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "CREDIT",
        "amount_uc": penalty, "reason": "NO_PICKUP_PENALTY_REFUND",
        "order_number": num, "created_at": now})
    logger.info("Pénalité %s UC remboursée (retrait tardif) — commande %s", penalty, num)
    try:
        client = await db.users.find_one({"id": order.get("user_id")},
                                         {"_id": 0, "email": 1, "contact_name": 1})
        if client and client.get("email"):
            fresh = await db.lolodrive_wallets.find_one({"id": wallet["id"]}, {"_id": 0, "balance_uc": 1})
            from brevo_service import send_email, _wrap_html
            subject = f"✅ Pénalité remboursée — commande {num} retirée"
            body = f"""
              <p>Bonjour {((client.get('contact_name') or '').split() or [''])[0]},</p>
              <p>Votre commande <strong>{num}</strong> a bien été retirée. La pénalité de non-retrait de
              <strong style='color:#10b981'>{penalty:g} UC ({penalty / 10:.2f} €)</strong> vous a été
              recréditée sur votre CREDI'SCOP.</p>
              <p>Nouveau solde : <strong>{(fresh or {}).get('balance_uc', 0):g} UC</strong>.</p>
              <p style='color:#999;font-size:11px;margin-top:12px'>Merci de votre confiance — Réseau LOLODRIVE by O'SCOP.</p>
            """
            await send_email(to_email=client["email"], to_name=client.get("contact_name"), subject=subject,
                             html_content=_wrap_html(subject, body),
                             text_content=f"Commande {num} retirée : pénalité de {penalty:g} UC recréditée sur votre CREDI'SCOP.",
                             tags=["no_pickup_penalty_refund"])
    except Exception as exc:
        logger.warning("Email remboursement pénalité %s : %s", num, exc)


async def _credit_quiet_slot_bonus(order_id: str):
    """Crédite le bonus créneau calme au retrait effectif (idempotent)."""
    order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
    bonus = int(order.get("quiet_slot_bonus_uc") or 0) if order else 0
    if not order or bonus <= 0 or order.get("quiet_bonus_credited"):
        return
    wallet = await get_or_create_wallet(order["user_id"])
    await db.lolodrive_wallets.update_one(
        {"id": wallet["id"]},
        {"$inc": {"balance_uc": bonus}, "$set": {"updated_at": datetime.utcnow()}})
    await db.lolodrive_wallet_ledger.insert_one({
        "id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "CREDIT",
        "amount_uc": bonus, "reason": "QUIET_SLOT_BONUS", "order_id": order_id,
        "created_at": datetime.utcnow()})
    await db.lolodrive_orders.update_one({"id": order_id}, {"$set": {"quiet_bonus_credited": True}})
    from core_deps import create_notification
    await create_notification(
        notification_type="lolodrive_quiet_bonus",
        title=f"Bonus créneau calme : +{bonus} UC",
        message=f"Merci d'avoir choisi un créneau calme pour la commande {order.get('order_number')} : {bonus} UC viennent d'être crédités sur votre wallet.",
        target_roles=[],
        target_user_id=order["user_id"],
        data={"order_id": order_id, "link": "/espace-pass"})


@lolodrive_pos_router.post("/pos/orders/{order_id}/status")
async def pos_update_order_status(order_id: str, request: StatusUpdate, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    now = datetime.utcnow()
    extra = {"updated_at": now}
    existing = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0, "status": 1, "pickup_token": 1})
    if not existing:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if request.status == OrderStatus.FULFILLED and existing.get("status") == OrderStatus.FULFILLED.value:
        raise HTTPException(status_code=409, detail="Cette commande a déjà été retirée")
    if request.status == OrderStatus.PREPARING:
        extra["prepared_at"] = now
    if request.status == OrderStatus.READY:
        extra["ready_at"] = now
        if not existing.get("pickup_token"):
            extra["pickup_token"] = uuid.uuid4().hex  # QR passe-relais à usage unique
    if request.status == OrderStatus.FULFILLED:
        extra["fulfilled_at"] = now
    await db.lolodrive_orders.update_one({"id": order_id}, {"$set": {"status": request.status.value, **extra}})
    if request.status == OrderStatus.FULFILLED:
        try:
            await _refund_no_pickup_penalty(order_id)
        except Exception as exc:
            logger.warning(f"Remboursement pénalité {order_id}: {exc}")
        try:
            await _credit_quiet_slot_bonus(order_id)
        except Exception as exc:
            logger.warning(f"Bonus créneau calme {order_id}: {exc}")
    await _broadcast_pos_event("order.status_changed", {"order_id": order_id, "status": request.status.value})
    try:
        from erp_webhooks import dispatch_lolodrive_order_event
        await dispatch_lolodrive_order_event(
            order_id, event="lolodrive.order.status", extra={"status": request.status.value})
    except Exception:
        pass
    # Brevo email+SMS notification on READY (best-effort)
    if request.status == OrderStatus.READY:
        try:
            order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
            if order:
                from core_deps import create_notification
                await create_notification(
                    notification_type="lolodrive_order_ready",
                    title=f"Commande prête : {order.get('order_number')}",
                    message="Votre commande vous attend au relais. Votre QR de retrait unique est affiché en haut de votre catalogue et dans votre espace PASS.",
                    target_roles=[],
                    target_user_id=order.get("user_id"),
                    data={"order_id": order_id, "link": "/catalogue-lolodrive"})
        except Exception as exc:
            logger.warning(f"Cloche commande prête {order_id}: {exc}")
        try:
            order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
            if order:
                user_doc = await db.users.find_one({"id": order.get("user_id")}, {"_id": 0, "email": 1, "contact_name": 1, "first_name": 1, "phone": 1, "preferred_language": 1})
                pickup = "Point de retrait LOLODRIVE"
                pt = None
                if order.get("lolo_point_id") or order.get("reference_point_id"):
                    pt = await db.lolodrive_points.find_one(
                        {"id": order.get("lolo_point_id") or order.get("reference_point_id")},
                        {"_id": 0, "name": 1, "code": 1, "manager_user_id": 1})
                    if pt:
                        pickup = pt.get("name") or pt.get("code") or pickup
                if user_doc and user_doc.get("email"):
                    slot_label = order.get("pickup_slot_label")
                    if slot_label and order.get("pickup_date"):
                        try:
                            slot_label = f"{datetime.strptime(order['pickup_date'], '%Y-%m-%d').strftime('%d/%m')} — {slot_label}"
                        except ValueError:
                            pass
                    res = await notify_order_ready(
                        to_email=user_doc["email"],
                        to_name=user_doc.get("contact_name"),
                        to_phone=user_doc.get("phone"),
                        order_number=str(order.get("order_number") or order.get("id", ""))[:32],
                        pickup_point=pickup,
                        slot_label=slot_label,
                        lang=(user_doc.get("preferred_language") or "fr"),
                    )
                    # Accusé d'envoi : canaux réellement confirmés par Brevo (acceptés par l'opérateur)
                    await db.lolodrive_orders.update_one(
                        {"id": order_id},
                        {"$set": {"ready_channels": {"sms": bool(res.get("sms")),
                                                     "email": bool(res.get("email")),
                                                     "at": datetime.utcnow().isoformat()}}})
                    # SMS non parti → cloche gérant pour appel manuel du client
                    if not res.get("sms") and pt and pt.get("manager_user_id"):
                        try:
                            from core_deps import create_notification
                            c_name = user_doc.get("first_name") or user_doc.get("contact_name") or "Client"
                            c_phone = user_doc.get("phone") or "pas de téléphone renseigné"
                            c_email = user_doc.get("email") or ""
                            await create_notification(
                                notification_type="lolodrive_ready_sms_failed",
                                title=f"SMS non envoyé — {order.get('order_number')}",
                                message=(f"Le client n'a pas pu être alerté par SMS. Contact direct : {c_name}"
                                         f" — {c_phone} — {c_email}. Pensez à l'appeler manuellement pour organiser son retrait."),
                                target_roles=[],
                                target_user_id=pt["manager_user_id"],
                                data={"order_id": order_id, "link": "/lolo-point/dashboard",
                                      "customer_name": c_name, "customer_phone": user_doc.get("phone"),
                                      "customer_email": user_doc.get("email")})
                        except Exception as exc:
                            logger.warning(f"Cloche SMS non parti {order_id}: {exc}")
        except Exception as exc:
            logger.warning(f"Brevo order-ready notification failed: {exc}")
    return {"ok": True, "order_id": order_id, "status": request.status.value}

@lolodrive_pos_router.post("/pos/orders/{order_id}/remind")
async def pos_remind_pickup(order_id: str, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    """Relance manuelle SMS d'une commande prête non retirée."""
    order = await db.lolodrive_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if order.get("status") != OrderStatus.READY.value:
        raise HTTPException(status_code=400, detail="Seules les commandes prêtes peuvent être relancées")
    client = await db.users.find_one(
        {"id": order.get("user_id")}, {"_id": 0, "email": 1, "contact_name": 1, "phone": 1})
    if not client or not client.get("phone"):
        raise HTTPException(status_code=400, detail="Client sans numéro de téléphone")
    point_name = "votre relais LOLODRIVE"
    if order.get("lolo_point_id"):
        pt = await db.lolodrive_points.find_one({"id": order["lolo_point_id"]}, {"_id": 0, "name": 1, "code": 1})
        if pt:
            point_name = pt.get("name") or pt.get("code") or point_name
    num = str(order.get("order_number") or order_id)[:32]
    from brevo_service import send_sms
    await send_sms(
        client["phone"],
        f"KDMARCHE x O'SCOP : rappel de votre relais, la commande #{num} vous attend "
        f"({point_name}). Munissez-vous de votre QR-code.",
        tag="pickup_reminder_manual")
    await db.lolodrive_orders.update_one(
        {"id": order_id}, {"$set": {"manual_remind_at": datetime.utcnow()}})
    return {"ok": True, "order_id": order_id, "sms": True}


@lolodrive_pos_router.post("/pos/orders/{order_id}/scan")
async def pos_scan(order_id: str, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    # QR passe-relais : la valeur scannée peut être un token à usage unique « pickup:<hex> »
    if order_id.startswith("pickup:"):
        order = await db.lolodrive_orders.find_one({"pickup_token": order_id[7:]})
    else:
        order = await db.lolodrive_orders.find_one({"id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="QR ou commande inconnu")
    if order["status"] == OrderStatus.FULFILLED.value:
        raise HTTPException(status_code=409, detail="Ce QR a déjà été utilisé : commande déjà retirée")
    if order["status"] not in [OrderStatus.READY.value, OrderStatus.PAID.value]:
        raise HTTPException(status_code=400, detail="Commande non prête")
    oid = order["id"]
    await db.lolodrive_orders.update_one({"id": oid}, {"$set": {"status": OrderStatus.FULFILLED.value, "fulfilled_at": datetime.utcnow(), "updated_at": datetime.utcnow(), "pickup_token_used": True}})
    try:
        await _apply_drive_stock(oid)
    except Exception as exc:
        logger.warning(f"Stock drive {oid}: {exc}")
    try:
        await _refund_no_pickup_penalty(oid)
    except Exception as exc:
        logger.warning(f"Remboursement pénalité {oid}: {exc}")
    try:
        await _credit_quiet_slot_bonus(oid)
    except Exception as exc:
        logger.warning(f"Bonus créneau calme {oid}: {exc}")
    await _broadcast_pos_event("order.fulfilled", {"order_id": oid})
    return {"ok": True, "order_id": oid, "order_number": order.get("order_number"), "status": OrderStatus.FULFILLED.value}


@lolodrive_pos_router.post("/pos/orders/{order_id}/cancel")
async def pos_cancel_order(order_id: str, payload: dict, user: dict = Depends(require_roles("GERANT_LOLO_POINT", "OPERATEUR_POS"))):
    """Annulation / signalement d'un problème par l'opérateur POS.
    payload = {"reason": "...", "refund_uc": bool}. Si refund_uc=True et commande payée en UC, recrédite le wallet.
    """
    order = await db.lolodrive_orders.find_one({"id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    if order["status"] in [OrderStatus.FULFILLED.value, OrderStatus.CANCELLED.value, OrderStatus.REFUNDED.value]:
        raise HTTPException(status_code=400, detail="Commande déjà finalisée")
    reason = (payload or {}).get("reason", "Annulation POS")
    refund_uc = (payload or {}).get("refund_uc", False)
    new_status = OrderStatus.CANCELLED.value
    extra = {"cancelled_at": datetime.utcnow(), "cancel_reason": reason}
    # Refund UC if requested and applicable
    if refund_uc and order.get("pay_with_uc") and order.get("total_uc"):
        wallet = await db.lolodrive_wallets.find_one({"user_id": order["user_id"]})
        if wallet:
            await db.lolodrive_wallets.update_one({"id": wallet["id"]}, {"$inc": {"balance_uc": order["total_uc"]}, "$set": {"updated_at": datetime.utcnow()}})
            await db.lolodrive_wallet_ledger.insert_one({"id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "CREDIT", "amount_uc": order["total_uc"], "reason": "ORDER_REFUND", "order_id": order_id, "created_at": datetime.utcnow()})
            new_status = OrderStatus.REFUNDED.value
            extra["refunded_at"] = datetime.utcnow()
    await db.lolodrive_orders.update_one({"id": order_id}, {"$set": {"status": new_status, "updated_at": datetime.utcnow(), **extra}})
    await _broadcast_pos_event("order.cancelled", {"order_id": order_id, "status": new_status, "reason": reason})
    return {"ok": True, "order_id": order_id, "status": new_status, "reason": reason}


async def _broadcast_pos_event(event_type: str, payload: dict):
    """Broadcast LOLODRIVE POS events to all admin WebSocket clients."""
    try:
        from routes_websockets import manager
        await manager.broadcast_to_admins({
            "type": "lolodrive_pos_event",
            "payload": {"event": event_type, "data": payload, "timestamp": datetime.utcnow().isoformat()},
        })
    except Exception:
        pass


@lolodrive_pos_router.get("/admin/kpi/dashboard")
async def admin_kpi_dashboard(admin: dict = Depends(require_admin)):
    """Tableau de bord enrichi : UC en circulation, top produits, alertes, CA jour/mois."""
    now = datetime.utcnow()
    today = datetime(now.year, now.month, now.day)
    month_start = datetime(now.year, now.month, 1)
    # UC en circulation
    pipeline = [{"$group": {"_id": None, "total_uc": {"$sum": "$balance_uc"}}}]
    uc_circ_doc = await db.lolodrive_wallets.aggregate(pipeline).to_list(1)
    uc_in_circulation = uc_circ_doc[0]["total_uc"] if uc_circ_doc else 0
    # UC consommées (DEBIT all-time)
    pipeline_consumed = [{"$match": {"type": "DEBIT"}}, {"$group": {"_id": None, "total": {"$sum": "$amount_uc"}}}]
    consumed_doc = await db.lolodrive_wallet_ledger.aggregate(pipeline_consumed).to_list(1)
    uc_consumed = consumed_doc[0]["total"] if consumed_doc else 0
    # CA jour & mois (statut PAID/PREPARING/READY/FULFILLED)
    paid_statuses = [OrderStatus.PAID.value, OrderStatus.PREPARING.value, OrderStatus.READY.value, OrderStatus.FULFILLED.value]
    ca_today = await db.lolodrive_orders.aggregate([
        {"$match": {"status": {"$in": paid_statuses}, "created_at": {"$gte": today}}},
        {"$group": {"_id": None, "count": {"$sum": 1}, "revenue": {"$sum": "$total_cents"}, "uc_orders": {"$sum": {"$cond": ["$pay_with_uc", 1, 0]}}}},
    ]).to_list(1)
    ca_today_data = ca_today[0] if ca_today else {"count": 0, "revenue": 0, "uc_orders": 0}
    ca_month = await db.lolodrive_orders.aggregate([
        {"$match": {"status": {"$in": paid_statuses}, "created_at": {"$gte": month_start}}},
        {"$group": {"_id": None, "count": {"$sum": 1}, "revenue": {"$sum": "$total_cents"}}},
    ]).to_list(1)
    ca_month_data = ca_month[0] if ca_month else {"count": 0, "revenue": 0}
    # Top produits (30 derniers jours)
    from_30d = now - timedelta(days=30)
    top_products = await db.lolodrive_orders.aggregate([
        {"$match": {"status": {"$in": paid_statuses}, "created_at": {"$gte": from_30d}}},
        {"$unwind": "$items"},
        {"$group": {
            "_id": "$items.sku",
            "name": {"$first": "$items.name"},
            "qty": {"$sum": "$items.qty"},
            "revenue_cents": {"$sum": {"$multiply": ["$items.unit_cents", "$items.qty"]}},
            "catalog_type": {"$first": "$items.catalog_type"},
        }},
        {"$sort": {"qty": -1}},
        {"$limit": 5},
    ]).to_list(5)
    # Alertes
    alerts = []
    # PASS expirant J-3
    j3 = now + timedelta(days=3)
    pass_expiring = await db.lolodrive_passes.count_documents({"status": "ACTIVE", "ends_at": {"$lte": j3, "$gte": now}})
    if pass_expiring > 0:
        alerts.append({"severity": "warning", "icon": "alert-triangle", "message": f"{pass_expiring} PASS expirent dans moins de 3 jours"})
    # Commandes anciennes (PAID > 2h sans préparation)
    stale_paid = await db.lolodrive_orders.count_documents({"status": "PAID", "created_at": {"$lt": now - timedelta(hours=2)}})
    if stale_paid > 0:
        alerts.append({"severity": "critical", "icon": "clock", "message": f"{stale_paid} commande(s) payée(s) en attente >2h"})
    # Stock bas
    low_stock = await db.lolodrive_products.count_documents({"is_active": True, "stock_qty": {"$lt": 10}})
    if low_stock > 0:
        alerts.append({"severity": "warning", "icon": "package", "message": f"{low_stock} produit(s) avec stock < 10"})
    if not alerts:
        alerts.append({"severity": "ok", "icon": "check-circle", "message": "Aucune alerte. Tout est en ordre."})
    return {
        "uc_in_circulation": uc_in_circulation,
        "uc_consumed": uc_consumed,
        "ca_today": {"orders": ca_today_data["count"], "revenue_cents": ca_today_data["revenue"], "uc_orders": ca_today_data.get("uc_orders", 0)},
        "ca_month": {"orders": ca_month_data["count"], "revenue_cents": ca_month_data["revenue"]},
        "top_products": [{k: v for k, v in p.items() if k != "_id"} | {"sku": p["_id"]} for p in top_products],
        "alerts": alerts,
    }

