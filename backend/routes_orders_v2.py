"""
KDMARCHE × O'SCOP - Catalogue API Routes
Products, categories, pricing, cart, orders with ABAC gating
"""

from fastapi import APIRouter, HTTPException, Depends, status, Request, Query
from typing import List, Optional
from datetime import datetime
import uuid
import logging

from schema_catalog import (
    # Enums
    ProductStatus, PriceType, OrderStatus, CartStatus,
    # Categories
    CategoryCreate, CategoryResponse, CategoryInDB,
    # Products
    ProductCreate, ProductResponse, ProductInDB,
    # Pricing
    ZonePriceCreate, ZonePriceResponse, ZonePriceInDB,
    # Stock
    ZoneStockInDB,
    # Cart
    CartItemCreate, CartItemResponse, CartResponse, CartInDB,
    # Orders
    OrderCreate, OrderResponse, OrderInDB, OrderItemResponse,
    # Pickup
    PickupLocationResponse, PickupLocationInDB,
    # Defaults
    DEFAULT_CATEGORIES, DEFAULT_PICKUP_LOCATIONS, SAMPLE_PRODUCTS,
)
from schema_v2 import (
    OrgStatus, SubscriptionStatus, PartnerProvisionStatus,
    CustomerRole, LedgerDirection, LedgerStatus,
    AuditLogEntry, LedgerEntryInDB,
)
from abac_policy import ABACPolicyEngine, PolicyInput, PolicySubject, PolicyResource, PolicyData

logger = logging.getLogger(__name__)

# Router
orders_router = APIRouter(prefix="/api/v2/orders")

db = None

def set_orders_database(database):
    global db
    db = database

from routes_catalog import get_current_user_catalog, get_user_org_context, check_price_access, get_selected_zone, ensure_member_active
from routes_sale_model import build_roles_snapshot
from role_guards import ensure_can_buy
from charte_v33 import lot3_discount_cents
from primacop.orders_legacy import guard_cart, guard_generic_order

# ============== ORDERS ==============

@orders_router.post("", response_model=OrderResponse)
async def create_order(
    order_data: OrderCreate,
    current_user: dict = Depends(get_current_user_catalog),
    request: Request = None,
):
    """Create order from cart (EXW only)"""
    ensure_can_buy(current_user)
    membership = await db.org_memberships.find_one({"user_id": current_user["id"]})
    if not membership:
        raise HTTPException(status_code=400, detail="Aucune organisation associée")
    await ensure_member_active(membership["org_id"])
    
    # Check role
    if membership["role"] not in [CustomerRole.CUSTOMER_ORG_OWNER.value, CustomerRole.CUSTOMER_ORG_BUYER.value]:
        raise HTTPException(status_code=403, detail="Rôle non autorisé à commander")

    # Get cart
    cart = await db.carts.find_one({"id": order_data.cart_id})
    if not cart or cart["org_id"] != membership["org_id"]:
        raise HTTPException(status_code=404, detail="Panier non trouvé")
    
    if not cart.get("items"):
        raise HTTPException(status_code=400, detail="Panier vide")
    await guard_cart(db, cart)
    
    zone_code = cart["zone_code"]
    
    # ABAC check
    org, subscription, partner, _, entitled_zones = await get_user_org_context(current_user)
    
    if not org or org.get("status") != OrgStatus.APPROVED.value:
        raise HTTPException(status_code=403, detail="Organisation non approuvée")
    
    if not subscription or subscription.get("status") != SubscriptionStatus.ACTIVE.value:
        raise HTTPException(status_code=403, detail="Abonnement inactif")
    
    if not partner or partner.get("status") != PartnerProvisionStatus.ACCESS_ENABLED.value:
        raise HTTPException(status_code=403, detail="Accès KDMARCHE non activé")
    
    if zone_code not in entitled_zones:
        raise HTTPException(status_code=403, detail="Zone non autorisée")
    
    # Check pickup location
    pickup = await db.pickup_locations.find_one({
        "id": order_data.pickup_location_id,
        "zone_code": zone_code,
        "is_active": True,
    })
    if not pickup:
        raise HTTPException(status_code=400, detail="Point de retrait invalide pour cette zone")

    # Facturation CPC de l'action (uniquement si toutes les validations passent)
    from click_billing import charge_click
    await charge_click(db, current_user["id"], "Validation de commande")

    # Create order
    order_dict = {
        "id": str(uuid.uuid4()),
        "order_number": f"KDM-{datetime.utcnow().strftime('%Y%m%d')}-{str(uuid.uuid4())[:8].upper()}",
        "org_id": membership["org_id"],
        "zone_code": zone_code,
        "status": OrderStatus.PENDING.value,
        "incoterm": "EXW",  # Always EXW
        "pickup_location_id": order_data.pickup_location_id,
        "items": cart["items"],
        "items_count": len(cart["items"]),
        "roles_snapshot": await build_roles_snapshot(db, cart["items"]),
        "subtotal_ht_cents": cart["subtotal_ht_cents"],
        "tax_cents": cart["tax_cents"],
        "total_ttc_cents": cart["total_ttc_cents"],
        "notes": order_data.notes,
        "source_cta": order_data.source_cta if (order_data.source_cta or "").startswith("territoire_") else None,
        "created_by_user_id": current_user["id"],
        "is_installment": False,
        "installment_plan": None,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }

    # Remise Charte v3.3 « Lot de 3 » (-8 % par lot complet, si remise fournisseur >= 8 %)
    lot3_total_discount = 0
    lot3_items = []
    for it in cart["items"]:
        qty = int(it.get("quantity", 0))
        if qty < 3:
            continue
        prod = await db.products.find_one(
            {"$or": [{"id": it.get("product_id")}, {"sku": it.get("product_sku")}]},
            {"_id": 0, "image_lot3": 1, "supplier_discount_pct": 1})
        if not prod:
            continue
        disc = lot3_discount_cents(prod, qty, int(it.get("price_ht_cents", 0)))
        if disc > 0:
            lot3_total_discount += disc
            lot3_items.append({"sku": it.get("product_sku"), "discount_cents": disc})
    if lot3_total_discount > 0:
        new_subtotal = order_dict["subtotal_ht_cents"] - lot3_total_discount
        new_tax = int(new_subtotal * 0.085)
        order_dict["lot3_discount_cents"] = lot3_total_discount
        order_dict["lot3_items"] = lot3_items
        order_dict["subtotal_ht_cents"] = new_subtotal
        order_dict["tax_cents"] = new_tax
        order_dict["total_ttc_cents"] = new_subtotal + new_tax

    # Bon de retour (relance panier abandonné) : remise HT + code mono-usage
    if cart.get("return_code"):
        promo = await db.cart_return_codes.find_one({
            "code": cart["return_code"], "org_id": membership["org_id"], "used": False, "revoked": {"$ne": True},
        })
        if promo and promo["expires_at"] >= datetime.utcnow().isoformat():
            discount = round(cart["subtotal_ht_cents"] * promo["discount_percent"] / 100)
            new_subtotal = cart["subtotal_ht_cents"] - discount
            new_tax = int(new_subtotal * 0.085)
            order_dict["return_code"] = promo["code"]
            order_dict["return_discount_cents"] = discount
            order_dict["subtotal_ht_cents"] = new_subtotal
            order_dict["tax_cents"] = new_tax
            order_dict["total_ttc_cents"] = new_subtotal + new_tax
            await db.cart_return_codes.update_one(
                {"id": promo["id"]},
                {"$set": {"used": True, "used_at": datetime.utcnow().isoformat(), "order_id": order_dict["id"]}},
            )

    # Conversion des relances panier abandonné (fenêtre 7 jours)
    from datetime import timedelta as _td
    cutoff_7d = (datetime.utcnow() - _td(days=7)).isoformat()
    await db.abandoned_cart_reminders.update_many(
        {"org_id": membership["org_id"], "zone_code": zone_code,
         "sent_at": {"$gte": cutoff_7d}, "converted": {"$ne": True}},
        {"$set": {"converted": True, "converted_order_number": order_dict["order_number"],
                  "converted_at": datetime.utcnow().isoformat()}},
    )
    
    # Handle installment payment if requested
    MIN_INSTALLMENT_HT_CENTS = 550000  # 5500€ HT
    if order_data.use_installment:
        if cart["subtotal_ht_cents"] < MIN_INSTALLMENT_HT_CENTS:
            raise HTTPException(
                status_code=400, 
                detail=f"Le paiement échelonné est disponible à partir de 5 500€ HT. Votre commande: {cart['subtotal_ht_cents']/100:.2f}€"
            )
        
        # Calculate fees: HT × 20% + TVA 8.50% on fees
        subtotal_ht = cart["subtotal_ht_cents"]
        fees_ht = int(subtotal_ht * 0.20)  # 20% fees
        fees_tva = int(fees_ht * 0.085)  # 8.50% TVA on fees
        total_fees = fees_ht + fees_tva
        total_with_fees = cart["total_ttc_cents"] + total_fees
        
        # Create 4 installments
        installment_amount = total_with_fees // 4
        remainder = total_with_fees % 4
        
        installments = []
        from dateutil.relativedelta import relativedelta
        base_date = datetime.utcnow()
        
        for i in range(4):
            due_date = base_date + relativedelta(months=i)
            amount = installment_amount + (1 if i < remainder else 0)
            installments.append({
                "number": i + 1,
                "amount_cents": amount,
                "due_date": due_date.isoformat(),
                "status": "PENDING",
                "paid_at": None,
            })
        
        order_dict["is_installment"] = True
        order_dict["installment_plan"] = {
            "subtotal_ht_cents": subtotal_ht,
            "fees_ht_cents": fees_ht,
            "fees_tva_cents": fees_tva,
            "total_fees_cents": total_fees,
            "total_with_fees_cents": total_with_fees,
            "installments": installments,
            "created_at": datetime.utcnow().isoformat(),
        }
        
        logger.info(f"Installment order: {order_dict['order_number']} - Fees: {total_fees/100:.2f}€, Total: {total_with_fees/100:.2f}€")
    
    await db.orders.insert_one(order_dict)
    
    # Bonus parrainage filleul acheteur — première commande (fire-and-forget)
    import asyncio as _asyncio
    from routes_referral import maybe_pay_referral_bonus
    _asyncio.create_task(maybe_pay_referral_bonus(current_user["id"], event_label="première commande"))
    
    # Mark cart as converted
    await db.carts.update_one(
        {"id": cart["id"]},
        {"$set": {"status": CartStatus.CONVERTED.value, "updated_at": datetime.utcnow()}}
    )

    # Décrément automatique du stock territoire + libération des réservations panier
    from stock_reservations import decrement_stock_for_order
    await decrement_stock_for_order(
        db, membership["org_id"], zone_code, cart["items"],
        order_dict["order_number"], current_user.get("email", ""),
    )
    
    # Audit log
    audit = AuditLogEntry(
        org_id=membership["org_id"],
        actor_user_id=current_user["id"],
        actor_role=membership["role"],
        action="ORDER_CREATED",
        target_type="ORDER",
        target_id=order_dict["id"],
        meta={
            "order_number": order_dict["order_number"],
            "total_ttc": order_dict["total_ttc_cents"],
            "zone": zone_code,
            "is_installment": order_dict["is_installment"],
        },
        ip=request.client.host if request else None,
    )
    await db.audit_log.insert_one(audit.dict())
    
    logger.info(f"Order created: {order_dict['order_number']} for org {membership['org_id']}")
    
    return await _build_order_response(order_dict, pickup)


@orders_router.get("", response_model=List[OrderResponse])
async def list_orders(
    current_user: dict = Depends(get_current_user_catalog),
    status_filter: Optional[str] = None,
    skip: int = 0,
    limit: int = 20,
):
    """List user's orders"""
    membership = await db.org_memberships.find_one({"user_id": current_user["id"]})
    if not membership:
        raise HTTPException(status_code=400, detail="Aucune organisation associée")
    
    query = {"org_id": membership["org_id"]}
    if status_filter:
        query["status"] = status_filter
    
    orders = await db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    
    result = []
    for o in orders:
        pickup = await db.pickup_locations.find_one({"id": o["pickup_location_id"]})
        result.append(await _build_order_response(o, pickup))
    
    return result


@orders_router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: str,
    current_user: dict = Depends(get_current_user_catalog),
):
    """Get order details"""
    membership = await db.org_memberships.find_one({"user_id": current_user["id"]})
    if not membership:
        raise HTTPException(status_code=400, detail="Aucune organisation associée")
    
    order = await db.orders.find_one({"id": order_id})
    if not order or order["org_id"] != membership["org_id"]:
        raise HTTPException(status_code=404, detail="Commande non trouvée")
    
    pickup = await db.pickup_locations.find_one({"id": order["pickup_location_id"]})
    return await _build_order_response(order, pickup)


@orders_router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: str,
    reason: str = "Client request",
    current_user: dict = Depends(get_current_user_catalog),
):
    """Cancel order (if not yet processed)"""
    membership = await db.org_memberships.find_one({"user_id": current_user["id"]})
    if not membership:
        raise HTTPException(status_code=400, detail="Aucune organisation associée")
    
    order = await db.orders.find_one({"id": order_id})
    if not order or order["org_id"] != membership["org_id"]:
        raise HTTPException(status_code=404, detail="Commande non trouvée")
    
    # Can only cancel pending orders
    guard_generic_order(order)
    if order["status"] not in [OrderStatus.PENDING.value, OrderStatus.CONFIRMED.value]:
        raise HTTPException(status_code=400, detail="Commande ne peut plus être annulée")
    
    await db.orders.update_one(
        {"id": order_id},
        {"$set": {
            "status": OrderStatus.CANCELED.value,
            "canceled_at": datetime.utcnow(),
            "cancel_reason": reason,
            "updated_at": datetime.utcnow(),
        }}
    )
    
    updated = await db.orders.find_one({"id": order_id})

    # Ré-injection automatique du stock territoire
    from stock_reservations import restock_for_cancellation
    await restock_for_cancellation(
        db, order["zone_code"], order.get("items", []),
        order["order_number"], current_user.get("email", ""),
    )

    import asyncio
    from erp_webhooks import dispatch_order_event
    asyncio.create_task(dispatch_order_event(order_id, "order.status_changed",
                                             {"previous_status": order["status"], "new_status": OrderStatus.CANCELED.value, "reason": reason}))
    pickup = await db.pickup_locations.find_one({"id": updated["pickup_location_id"]})
    return await _build_order_response(updated, pickup)


async def _build_order_response(order: dict, pickup: dict = None) -> OrderResponse:
    """Build order response"""
    if order.get("primacop"):
        # Le suivi dédié publie une projection limitée. L'EXW ne reçoit ni les
        # instructions du fournisseur, ni le devis privé, ni les coordonnées.
        order = dict(order, logistics=None, carrier=None, freight_quote=None, installment_plan=None)
    items = [
        OrderItemResponse(
            product_id=i["product_id"],
            product_name=i["product_name"],
            product_sku=i["product_sku"],
            unit=i["unit"],
            quantity=i["quantity"],
            price_ht_cents=i["price_ht_cents"],
            line_total_ht_cents=i["line_total_ht_cents"],
            incoterms=i.get("incoterms") or [],
        )
        for i in order.get("items", [])
    ]
    
    # Check installment eligibility (>= 5500€ HT)
    MIN_INSTALLMENT_HT_CENTS = 550000
    installment_eligible = not order.get("primacop") and order["subtotal_ht_cents"] >= MIN_INSTALLMENT_HT_CENTS
    
    return OrderResponse(
        id=order["id"],
        order_number=order["order_number"],
        org_id=order["org_id"],
        zone_code=order["zone_code"],
        status=order["status"],
        incoterm=order["incoterm"],
        logistics=order.get("logistics"),
        pickup_location_id=order["pickup_location_id"],
        pickup_location_name=pickup["name"] if pickup else None,
        items=items,
        items_count=order["items_count"],
        subtotal_ht_cents=order["subtotal_ht_cents"],
        tax_cents=order["tax_cents"],
        total_ttc_cents=order["total_ttc_cents"],
        credits_used=order.get("credits_used", 0),
        notes=order.get("notes"),
        is_installment=order.get("is_installment", False),
        installment_plan=order.get("installment_plan"),
        installment_eligible=installment_eligible,
        confirmed_at=order.get("confirmed_at"),
        ready_at=order.get("ready_at"),
        picked_up_at=order.get("picked_up_at"),
        carrier=order.get("carrier"),
        carrier_pickup_confirmed_at=order.get("carrier_pickup_confirmed_at"),
        carrier_delivery_confirmed_at=order.get("carrier_delivery_confirmed_at"),
        freight_quote=order.get("freight_quote"),
        created_at=order["created_at"],
    )


# ============== ADMIN ROUTES ==============

@orders_router.get("/admin/all", response_model=List[OrderResponse])
async def admin_list_orders(
    current_user: dict = Depends(get_current_user_catalog),
    status_filter: Optional[str] = None,
    zone_filter: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
):
    """List all orders (admin ou COOPER)"""
    if not (current_user.get("is_admin") or (current_user.get("role") or "").upper() == "COOPER"):
        raise HTTPException(status_code=403, detail="Admin requis")
    
    query = {}
    if status_filter:
        query["status"] = status_filter
    if zone_filter:
        query["zone_code"] = zone_filter
    
    orders = await db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    
    result = []
    for o in orders:
        pickup = await db.pickup_locations.find_one({"id": o["pickup_location_id"]})
        result.append(await _build_order_response(o, pickup))
    
    return result


@orders_router.post("/admin/{order_id}/status", response_model=OrderResponse)
async def admin_update_order_status(
    order_id: str,
    new_status: OrderStatus,
    current_user: dict = Depends(get_current_user_catalog),
):
    """Update order status (admin ou COOPER)"""
    if not (current_user.get("is_admin") or (current_user.get("role") or "").upper() == "COOPER"):
        raise HTTPException(status_code=403, detail="Admin requis")
    
    order = await db.orders.find_one({"id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Commande non trouvée")
    guard_generic_order(order)
    
    update_data = {
        "status": new_status.value,
        "updated_at": datetime.utcnow(),
    }
    
    # Set timestamps based on status
    if new_status == OrderStatus.CONFIRMED:
        update_data["confirmed_at"] = datetime.utcnow()
    elif new_status == OrderStatus.READY_FOR_PICKUP:
        update_data["ready_at"] = datetime.utcnow()
    elif new_status == OrderStatus.PICKED_UP:
        update_data["picked_up_at"] = datetime.utcnow()
    elif new_status == OrderStatus.INVOICED:
        update_data["invoiced_at"] = datetime.utcnow()
    elif new_status == OrderStatus.PAID:
        update_data["paid_at"] = datetime.utcnow()
    
    await db.orders.update_one({"id": order_id}, {"$set": update_data})
    
    updated = await db.orders.find_one({"id": order_id})

    import asyncio
    from erp_webhooks import dispatch_order_event
    asyncio.create_task(dispatch_order_event(order_id, "order.status_changed",
                                             {"previous_status": order["status"], "new_status": new_status.value}))
    from order_sms import send_order_status_sms
    asyncio.create_task(send_order_status_sms(db, order_id, new_status.value))

    # Cashback COOP'ACT (Charte v3.3) : crédite des UCC à l'acheteur à la confirmation
    if new_status == OrderStatus.CONFIRMED:
        try:
            from charte_v33 import cashback_ucc
            from lolodrive_checkout_apply import _get_or_create_wallet
            buyer_uid = updated.get("created_by_user_id")
            if buyer_uid:
                amount_ttc_cents = updated.get("total_ttc_cents") or 0
                ucc = await cashback_ucc(db, buyer_uid, amount_ttc_cents)
                if ucc > 0:
                    wallet = await _get_or_create_wallet(buyer_uid)
                    await db.lolodrive_wallets.update_one(
                        {"id": wallet["id"]},
                        {"$inc": {"balance_uc": ucc}, "$set": {"updated_at": datetime.utcnow()}})
                    await db.lolodrive_wallet_ledger.insert_one({
                        "id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "CREDIT",
                        "amount_uc": ucc, "reason": f"COOPACT_CASHBACK:{updated.get('order_number')}",
                        "created_at": datetime.utcnow()})
                    logger.info("Cashback COOP'ACT +%d UCC → %s (commande %s)", ucc, buyer_uid, updated.get("order_number"))
        except Exception as e:
            logger.warning("Cashback COOP'ACT commande %s non crédité: %s", order_id, e)

    # Webhook comptable CMC : vente validée (arrière-plan, non bloquant)
    if new_status == OrderStatus.CONFIRMED:
        try:
            from cmc_sync import schedule_cmc_sale
            buyer_user = await db.users.find_one(
                {"id": updated.get("created_by_user_id")},
                {"_id": 0, "email": 1, "contact_name": 1, "name": 1, "company_name": 1}) or {}
            org = await db.organizations.find_one(
                {"id": updated.get("org_id")}, {"_id": 0, "name": 1}) or {}
            schedule_cmc_sale(
                invoice_ref=updated.get("order_number") or order_id,
                amount_ht=(updated.get("subtotal_ht_cents") or 0) / 100,
                amount_tva=(updated.get("tax_cents") or 0) / 100,
                amount_ttc=(updated.get("total_ttc_cents") or 0) / 100,
                payment_method=updated.get("payment_method") or updated.get("payment_mode") or "non renseigné",
                buyer={"email": buyer_user.get("email"),
                       "name": buyer_user.get("contact_name") or buyer_user.get("name"),
                       "company": buyer_user.get("company_name") or org.get("name")},
                source="catalogue_v2")
        except Exception as e:
            logger.warning("Webhook CMC vente %s non déclenché: %s", order_id, e)

        # Cashback COOP'ACT Charte v3.3 : crédit UCC à l'acheteur (arrière-plan, non bloquant)
        try:
            from charte_v33 import cashback_ucc
            from lolodrive_checkout_apply import _get_or_create_wallet
            cb = await cashback_ucc(db, updated["created_by_user_id"], updated.get("total_ttc_cents") or 0)
            if cb > 0:
                wallet = await _get_or_create_wallet(updated["created_by_user_id"])
                await db.lolodrive_wallets.update_one(
                    {"id": wallet["id"]},
                    {"$inc": {"balance_uc": cb}, "$set": {"updated_at": datetime.utcnow()}})
                await db.lolodrive_wallet_ledger.insert_one({
                    "id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "CREDIT",
                    "amount_uc": cb, "reason": f"COOPACT_CASHBACK:{updated.get('order_number')}",
                    "created_at": datetime.utcnow()})
                await db.orders.update_one({"id": order_id}, {"$set": {"cashback_ucc": cb}})
                logger.info("Cashback COOP'ACT +%d UCC à %s (commande %s)", cb, updated["created_by_user_id"], updated.get("order_number"))
        except Exception as e:
            logger.warning("Cashback COOP'ACT commande %s non crédité: %s", order_id, e)

    # Rétention de garantie 5% sur facture (contrats d'engagement de volume)
    if new_status in (OrderStatus.INVOICED, OrderStatus.PAID):
        try:
            from routes_vendor_contracts import apply_invoice_retention
            await apply_invoice_retention(db, updated)
        except Exception as e:
            logger.error(f"Invoice retention failed for order {order_id}: {e}")

    pickup = await db.pickup_locations.find_one({"id": updated["pickup_location_id"]})
    return await _build_order_response(updated, pickup)
