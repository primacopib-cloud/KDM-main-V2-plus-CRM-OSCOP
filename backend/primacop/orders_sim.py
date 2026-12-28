"""Recette sans client, Stripe, Alibaba ou collection commerciale."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .orders import _entry
from .orders_payment import now


async def simulate(manager, actor):
    async def accept(_):
        return {"alibaba_order_id": "DEMO-ALIBABA-01"}

    async def interrupted(_):
        raise TimeoutError()

    stamp = now()
    end = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    # Scénario purement fictif. La marge de 16 € porte sur deux unités.
    quote = dict(quantity=2, unit_price_cents=4000, total_cents=4000, currency="EUR",
                 total_eur_cents=6400, margin_cents=1600, expires_at=end, days=8, freight="12.00")
    row = dict(line_id="DEMO-L1", product_id="DEMO-P1", sku="DEMO-001",
               alibaba_product_id="DEMO-101", variant_id="DEMO-A", quantity=2)
    run = uuid4().hex[:12]
    for suffix, send in (("01", accept), ("02", interrupted)):
        ref = f"SIM-{run}-{suffix}"
        lot = dict(_id=ref, id=ref, reference=ref, mode="simulation",
                   vendor_id="simulation", order_id=ref, order_number="DEMO-" + suffix,
                   account_id="DEMO", supplier_id="DEMO-F", destination="97139 GP",
                   delivery_mode="direct", recipient="Client fictif", items=[row], quote=quote,
                   total_cents=4000, currency="EUR", total_eur_cents=6400, margin_cents=1600,
                   status="draft", payment_status="simulated", supplier_payment_status="simulated",
                   alibaba_order_id=None, parcels=[], created_at=stamp, updated_at=stamp, incident="",
                   history=[_entry(actor, "draft", "Commande fictive. Aucun encaissement.")])
        await manager.lots.insert_one(lot)
        lot = await manager._transition(lot, actor, "checking", "Vérification du devis fictif.")
        lot = await manager._transition(lot, actor, "sending", "Transmission au simulateur local.")
        lot = await manager._dispatch(lot, actor, send)
        if lot["status"] == "sent":
            for i, status in enumerate(("partial", "delivered"), 1):
                parcel = dict(tracking_number=f"DEMO-COLIS-{i}", carrier="Transport simulé", status="delivered")
                lot = await manager._merge(lot, actor, {"parcels": [parcel], "status": status})
        await manager.lots.update_one({"_id": ref}, {"$set": {"supplier_payment_status": "simulated"}})
    return await manager.list_orders()
