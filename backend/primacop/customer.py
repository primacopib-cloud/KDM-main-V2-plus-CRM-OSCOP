"""Vente livrée, isolée du retrait EXW. Une offre et une adresse par commande."""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid5

import httpx
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from pydantic import Field
from pymongo.errors import DuplicateKeyError

from .catalog import local_id, usable, NAMESPACE
from .fulfillment import Address
from .orders_payment import _account
from .pricing import Form
from .settings import SITE, ZONE, MODEL, audit, now, operational, require, trusted_auth


class Checkout(Form):
    product_id: str = Field(pattern=r"^pac-[a-f0-9-]{36}$")
    quote_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    accepted: bool = Field(strict=True)
    request_id: UUID
    address: Address


def version(row):
    fields = {k: row[k] for k in ("id", "account_id", "title_fr", "supplier_id", "quote")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def offer(row):
    q = usable(row)
    require(row["status"] == "published" and q.get("all_included"),
            "Livraison à confirmer auprès de KDMARCHÉ.")
    require(datetime.fromisoformat(q["expires_at"]) > now() + timedelta(minutes=35),
            "Ce devis arrive à échéance. Demandez son actualisation.")
    return {**{k: q[k] for k in ("quantity", "postal_code", "total_ttc_cents", "subtotal_ht_cents",
            "tax_cents", "delivery_mode", "carrier", "days", "incoterm", "expires_at")},
            "product_id": local_id(row), "product_name": row["title_fr"], "quote_version": version(row),
            "included": "Transport jusqu’à votre adresse en Guadeloupe, formalités et taxes inclus.",
            "due_on_delivery_cents": 0}


async def buyer(request: Request):
    from routes_catalog import get_current_user_catalog, get_user_org_context, check_price_access
    from role_guards import ensure_can_buy
    from schema_v2 import CustomerRole
    user = await get_current_user_catalog(request)
    require(user.get("is_active", True), "Compte inactif.", 403)
    ensure_can_buy(user)
    org, _, _, member, _ = await get_user_org_context(user)
    require(org and member and member["org_id"] == org["id"] and member["role"] in
            (CustomerRole.CUSTOMER_ORG_OWNER.value, CustomerRole.CUSTOMER_ORG_BUYER.value)
            and await check_price_access(user, ZONE), "Accès acheteur Guadeloupe requis.", 403)
    return user["id"], org["id"]


def _stripe_config():
    account = _account()
    key = os.getenv("STRIPE_KDMARCHE_LIVE_KEY", "")
    require(key.startswith(("sk_live_", "rk_live_")) and os.getenv("ALIBABA_STRIPE_WEBHOOK_SECRET", "").startswith("whsec_"),
            "Paiement KDMARCHÉ indisponible.", 503)
    return account, key


async def session(order):
    """Réutiliser le même appel Stripe, y compris si la réponse précédente a été perdue."""
    account, key = _stripe_config()
    oid, number = order["id"], order["order_number"]
    price, item = order["total_ttc_cents"], order["items"][0]
    target = SITE + "/catalogue?primacop_order=" + oid
    data = {"mode": "payment", "client_reference_id": oid, "payment_method_types[0]": "card",
            "success_url": target, "cancel_url": target, "expires_at": order["primacop_checkout_until"],
            "line_items[0][price_data][currency]": "eur",
            "line_items[0][price_data][product_data][name]": f"{item['quantity']} × {item['product_name']}",
            "line_items[0][price_data][unit_amount]": price, "line_items[0][quantity]": 1}
    for prefix in ("metadata", "payment_intent_data[metadata]"):
        data[prefix + "[order_id]"] = oid
        data[prefix + "[order_number]"] = number
    try:
        async with httpx.AsyncClient(base_url="https://api.stripe.com/v1/", timeout=10,
                                     headers={"Authorization": "Bearer " + key}, follow_redirects=False) as client:
            owner = (await client.get("account")).raise_for_status().json()
            require(owner.get("id") == account and owner.get("charges_enabled") is True,
                    "Bénéficiaire KDMARCHÉ non confirmé.", 503)
            result = (await client.post("checkout/sessions", data=data,
                                        headers={"Idempotency-Key": oid})).raise_for_status().json()
            require(result.get("livemode") is True and result.get("currency") == "eur"
                    and result.get("amount_total") == price and result.get("client_reference_id") == oid
                    and result.get("status") == "open" and re.fullmatch(r"cs_live_[a-zA-Z0-9_]+", result["id"])
                    and urlsplit(result["url"])[:2] == ("https", "checkout.stripe.com"),
                    "Session de paiement non vérifiée.", 503)
            return result["id"], result["url"]
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(503, "Paiement indisponible. Vérifiez la commande avant de recommencer.") from None


async def checkout(db, cfg, fulfillment, row, data, actor, org_id):
    from routes_sale_model import build_roles_snapshot

    require(data.accepted and offer(row)["quote_version"] == data.quote_version
            and local_id(row) == data.product_id, "Prix ou conditions modifiés. Relisez le devis.")
    _stripe_config()
    prod, address, generation = await fulfillment.verify(row, data.address)
    q = row["quote"]
    require(50 <= q["total_ttc_cents"] <= 99999999, "Total hors limites du paiement en ligne.")
    oid = str(uuid5(NAMESPACE, f"{org_id}|{actor}|{data.request_id}"))
    item = dict(id=oid, product_id=prod["id"], sku=prod["sku"], product_sku=prod["sku"],
                product_name=prod["name"], unit=prod["unit"], quantity=q["quantity"],
                price_ht_cents=q["unit_price_cents"], line_total_ht_cents=q["subtotal_ht_cents"],
                vendor_id=cfg["vendor_id"], sale_model=MODEL, incoterms=[q["incoterm"]])
    roles = await build_roles_snapshot(db, [item])
    require(roles["items"][0]["sale_model"] == MODEL, "Vendeur modifié.")
    cipher = Fernet(cfg["token_key"])
    saved_address = {"sealed": cipher.encrypt(data.address.model_dump_json().encode()).decode(),
                     "shipment": cipher.encrypt(json.dumps(address).encode()).decode()}
    snapshot = dict(vendor_id=cfg["vendor_id"], account_id=row["account_id"], supplier_id=row["supplier_id"],
                    product_id=prod["id"], sku=prod["sku"], alibaba_product_id=row["product_id"],
                    variant_id=row["sku_id"], quantity=q["quantity"], quote=q, delivery_mode=q["delivery_mode"],
                    destination=q["postal_code"] + " GP", address=saved_address, draft_id=row["id"])
    moment = now()
    order = dict(id=oid, order_number="PAC-" + oid.replace("-", "").upper(), org_id=org_id,
                 zone_code=ZONE, status="PENDING", payment_status="pending", payment_method="stripe_checkout",
                 pickup_location_id="", incoterm=q["incoterm"], created_at=moment, updated_at=moment,
                 created_by_user_id=actor, items=[item], items_count=1, roles_snapshot=roles, is_installment=False,
                 subtotal_ht_cents=q["subtotal_ht_cents"], tax_cents=q["tax_cents"], total_ttc_cents=q["total_ttc_cents"],
                 primacop=snapshot, primacop_checkout_until=int((moment + timedelta(minutes=33)).timestamp()))
    try:
        await db.orders.update_one({"_id": oid}, {"$setOnInsert": order}, upsert=True)
    except DuplicateKeyError:
        pass
    saved = await db.orders.find_one({"_id": oid, "org_id": org_id, "created_by_user_id": actor, "status": "PENDING"})
    require(saved and saved.get("primacop_checkout_until", 0) > now().timestamp()
            and saved.get("items") == [item] and saved.get("primacop", {}).get("quote") == q
            and saved["primacop"]["account_id"] == row["account_id"]
            and Address.model_validate_json(cipher.decrypt(saved["primacop"]["address"]["sealed"].encode())) == data.address,
            "Demande déjà traitée ou modifiée. Consultez vos commandes.")
    require(await operational(db, cfg, purchase=True) == generation, "Paiement suspendu.")
    sid, url = await session(saved)
    outcome = await db.orders.update_one({"_id": oid, "status": "PENDING",
                                          "$or": [{"stripe_session_id": {"$exists": False}}, {"stripe_session_id": sid}]},
                                         {"$set": {"stripe_session_id": sid}})
    require(outcome.matched_count and await operational(db, cfg, purchase=True) == generation, "Session suspendue.")
    if outcome.modified_count:
        await audit(db, cfg, actor, "Paiement client proposé", oid)
    return {"url": url, "order_id": oid}


def customer_routes(router, db, cfg, fulfillment, orders):
    from .api import protect

    async def current(request: Request):
        require(cfg["enabled"] and cfg["mode"] == "production", "Livraison indisponible.", 404)
        trusted_auth(cfg)
        protect(request, cfg)
        return await buyer(request)

    async def lookup(product_id):
        await operational(db, cfg, purchase=True)
        require(re.fullmatch(r"pac-[a-f0-9-]{36}", product_id), "Offre introuvable.", 404)
        return await fulfillment.catalog.one(product_id[4:])

    @router.get("/api/primacop/offers/{product_id}")
    async def get_offer(product_id: str, user=Depends(current)):
        return offer(await lookup(product_id))

    @router.post("/api/primacop/checkout")
    async def pay(payload: Checkout, user=Depends(current)):
        return await checkout(db, cfg, fulfillment, await lookup(payload.product_id), payload, *user)

    @router.get("/api/primacop/orders/{order_id}")
    async def tracking(order_id: UUID, user=Depends(current)):
        oid = str(order_id)
        order = await db.orders.find_one({"id": oid, "org_id": user[1], "primacop.vendor_id": cfg["vendor_id"]},
                                         {"payment_status": 1, "primacop_incident": 1})
        require(order, "Commande introuvable.", 404)
        result = {"order_id": oid, "status": "pending", "payment_status": order["payment_status"]}
        if order.get("primacop_incident"):
            result["payment_status"] = "review"
        if await db.alibaba_lots.find_one({"order_id": oid, "vendor_id": cfg["vendor_id"]}, {"_id": 1}):
            result.update(await orders.customer(oid, user[1]))
        return result
