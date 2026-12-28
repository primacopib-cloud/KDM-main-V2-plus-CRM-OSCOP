"""Rapprochement périodique du paiement client. Ce module ne transmet aucun achat."""
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException

from .orders_payment import hold_payment, verify_payment
from .settings import MODEL, active_vendor, audit, now, require, stamp

ACTOR = "rapprochement-KDMARCHÉ"
SELLER = "PRIMACOP INTERNATIONAL BUSINESS (KDMARCHÉ)"


def guard_generic_invoice(order):
    """Le générateur historique ne désigne pas le vendeur et fixe un taux de TVA."""
    require(not order.get("primacop"),
            "Facturation PRIMACOP à traiter séparément par KDMARCHÉ après contrôle.")


async def _billing(db, cfg, order, review=False):
    """Une tâche de contrôle par vente, conservée jusqu'au traitement humain."""
    oid, at = order["id"], stamp()
    task = dict(order_id=oid, order_number=order["order_number"], vendor_id=cfg["vendor_id"],
                seller=SELLER, status="review" if review else "pending",
                total_ttc_cents=order["total_ttc_cents"], currency="EUR",
                created_at=at, updated_at=at)
    inserted = await db.alibaba_billing_tasks.update_one(
        {"_id": oid}, {"$setOnInsert": task}, upsert=True)
    if review:
        await db.alibaba_billing_tasks.update_one(
            {"_id": oid, "status": "pending"}, {"$set": {"status": "review", "updated_at": at}})
    if inserted.upserted_id:
        await audit(db, cfg, ACTOR, "facturation", oid, "À vérifier",
                    "Contrôler la facture KDMARCHÉ, le vendeur, la TVA et le règlement.")


async def _review(db, cfg, order, intent_id, issue):
    if intent_id:
        await hold_payment(db, intent_id)
    changed = await db.orders.update_one(
        {"_id": order["_id"], "primacop_incident": {"$ne": issue}},
        {"$set": {"primacop_incident": issue, "primacop_billing_status": "review"}})
    await _billing(db, cfg, order, review=True)
    if changed.modified_count:
        await audit(db, cfg, ACTOR, "rapprochement", order["id"], "À vérifier", issue)


async def _process(db, cfg, orders, order, lease):
    """Ne pas confondre l'état de vente, la facture et le brouillon fournisseur."""
    oid = order["id"]
    items = order.get("items") or []
    if not (len(items) == 1 and items[0].get("vendor_id") == cfg["vendor_id"]
            and items[0].get("sale_model") == MODEL):
        return "excluded"
    proof = await db.alibaba_stripe_proofs.find_one({"order_id": oid})
    if not proof:
        # L'événement peut arriver après la session ou être encore en réessai.
        return "pending"
    intent_id = proof["_id"]
    if proof.get("reversed") or order.get("status") in {"CANCELED", "CANCELLED", "REFUNDED"}:
        await _review(db, cfg, order, intent_id, "Annulation ou contestation. Vérifier la vente et l’achat.")
        return "review"
    try:
        verified = await verify_payment(db, order)
        require(verified == intent_id, "Plusieurs règlements possibles.")
    except HTTPException as exc:
        if exc.status_code == 503:
            raise
        await _review(db, cfg, order, intent_id, "Vérifier le montant, le bénéficiaire et le paiement Stripe.")
        return "review"
    lock = {"_id": order["_id"], "primacop_lease": lease, "status": order["status"],
            "stripe_session_id": order["stripe_session_id"], "total_ttc_cents": order["total_ttc_cents"],
            "primacop.vendor_id": cfg["vendor_id"]}
    if not order.get("primacop_paid_verified"):
        moment = now()
        updated = await db.orders.update_one(lock, {"$set": {
            "status": "PAID", "payment_status": "succeeded", "payment_method": "stripe_checkout",
            "stripe_payment_intent_id": verified, "amount_paid_cents": order["total_ttc_cents"],
            "paid_at": order.get("paid_at") or moment, "updated_at": moment,
            "primacop_paid_verified": True,
            "primacop_billing_status": order.get("primacop_billing_status") or "pending",
        }})
        require(updated.matched_count, "Vente modifiée pendant le rapprochement.")
        await audit(db, cfg, ACTOR, "paiement-client", oid, "OK", "Règlement intégral KDMARCHÉ vérifié.")
    await _billing(db, cfg, order)
    if order.get("primacop_incident"):
        return "review"
    linked = await db.alibaba_lots.find_one({"order_id": oid, "vendor_id": cfg["vendor_id"]})
    if linked:
        if linked.get("status") in ("sending", "checking"):
            await orders.reconcile(linked["id"], ACTOR)
        return "checked"
    # Une suspension bloque les nouveaux brouillons, sans masquer les remboursements.
    controls = await db.primacop_controls.find_one({"_id": "production"}) or {}
    if controls.get("paused"):
        return "pending"
    try:
        await orders.prepare(oid, ACTOR)
    except HTTPException as exc:
        if exc.status_code == 503:
            raise
        await _review(db, cfg, order, verified, "Vente payée. Vérifier l’offre, le devis et le lot d’achat.")
        return "review"
    await audit(db, cfg, ACTOR, "brouillon", oid, "OK", "Brouillon interne prêt pour contrôle.")
    return "prepared"


async def reconcile_sales(db, cfg, orders):
    """Appeler toutes les cinq minutes. File bornée, verrou individuel persistant.

    Les événements de remboursement interrompent immédiatement les lots associés
    dans record_payment. Le balayage récupère les mises à jour tardives.
    """
    counts = {}
    if not (cfg.get("enabled") is True and cfg.get("mode") == "production" and cfg.get("vendor_id")):
        return counts
    await active_vendor(db, cfg)
    query = {"primacop.vendor_id": cfg["vendor_id"], "stripe_session_id": {"$regex": "^cs_live_"},
             "$or": [{"primacop_next_check": {"$exists": False}}, {"primacop_next_check": {"$lte": now()}}]}
    batch = await db.orders.find(query, {"_id": 1}).sort("primacop_next_check", 1).limit(25).to_list(25)
    for candidate in batch:
        lease = uuid4().hex
        order = await db.orders.find_one_and_update({**query, "_id": candidate["_id"]}, {"$set": {
            "primacop_lease": lease, "primacop_next_check": now() + timedelta(minutes=10)}},
            return_document=True)
        if not order:
            continue
        try:
            result = await _process(db, cfg, orders, order, lease)
        except Exception:
            # Aucun corps de réponse fournisseur, secret ou adresse dans le journal.
            result = "error"
            await audit(db, cfg, ACTOR, "rapprochement", order.get("id"), "Erreur",
                        "Rapprochement différé. Contrôler les notifications et le compte marchand.")
        counts[result] = counts.get(result, 0) + 1
        delay = {"excluded": 1440, "review": 60, "checked": 60}.get(result, 5)
        await db.orders.update_one({"_id": order["_id"], "primacop_lease": lease}, {
            "$unset": {"primacop_lease": ""}, "$set": {"primacop_next_check": now() + timedelta(minutes=delay)}})
    return counts
