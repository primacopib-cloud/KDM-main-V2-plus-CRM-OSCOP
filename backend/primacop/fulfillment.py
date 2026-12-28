"""Contrôle du fournisseur, du fret et de la destination sur les deux parcours."""
import json
import os
import re
from decimal import Decimal
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from pydantic import Field

from .catalog import local_id, usable
from .gateway import AlibabaError
from .orders import _digest
from .pricing import Form, Label, Postcode, Quote, calculate, cents, unit_cost
from .products import FREIGHT, SHIP, TRACK, CREATE, INFO, STOCK, extract, normalize, plain
from .settings import MODEL, ZONE, require, operational

_TRADE_ID = re.compile(r"[1-9][0-9]{0,31}")
_DELAY = re.compile(r"(?:(\d{1,3})\s*(?:-|–|~|to)\s*)?(\d{1,3})(?:\s*(?:(?:working|business) )?days?)?", re.I)


class Address(Form):
    contact: Label
    street: Label
    city: Label
    postal_code: Postcode
    phone: str = Field(pattern=r"^\+590[0-9]{9}$")


def destination(data, q):
    require(data.postal_code == q["postal_code"] and data.postal_code not in {"97133", "97150"},
            "La zone du devis ne correspond pas à cette adresse.")
    if q["delivery_mode"] == "groupage":
        try:
            depot = json.loads(os.environ["ALIBABA_WAREHOUSE_CN"])
            require(depot["name"] and depot["name"] == q["warehouse"] and depot["approved"] is True,
                    "Entrepôt ou second trajet non validé.")
            result = {k: depot[k] for k in ("contact_person", "city", "zip", "address")}
            require(all(isinstance(v, str) and v.strip() for v in result.values()),
                    "Adresse de groupage incomplète.")
            telephone = depot["telephone"]
            require(isinstance(telephone, dict) and str(telephone.get("country")) == "86"
                    and re.fullmatch(r"[0-9]{5,15}", str(telephone.get("number", ""))),
                    "Coordonnées de l’entrepôt à vérifier.")
            result["telephone"] = {k: str(telephone.get(k, "")) for k in ("country", "area", "number")}
            return dict(result, country="China", country_code="CN")
        except (TypeError, KeyError, ValueError):
            raise HTTPException(409, "Groupage non configuré.") from None
    require(q["delivery_mode"] == "direct", "Mode de livraison inconnu.")
    return dict(contact_person=data.contact, address=data.street, city=data.city, zip=data.postal_code,
                country_code="GP", country="Guadeloupe",
                telephone={"country": "590", "area": "", "number": data.phone[4:]})


def options(response, country):
    """Garder uniquement les offres chiffrées, sur le trajet demandé, au départ de Chine."""
    rows = []
    if (country not in ("CN", "GP") or not isinstance(response, dict)
            or not isinstance(response.get("value"), list)):
        return rows
    for x in response["value"]:
        if (not isinstance(x, dict) or x.get("destination_country") != country
                or x.get("dispatch_country") != "CN" or not isinstance(x.get("fee"), dict)):
            continue
        fee = x["fee"]
        amount = str(fee.get("amount", "")).strip()
        currency = fee.get("currency")
        if (currency not in ("EUR", "USD", "CNY") or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8})?", amount)
                or Decimal(amount) > 10000000):
            continue
        code, term = x.get("vendor_code"), x.get("trade_term")
        delay = _DELAY.fullmatch(str(x.get("delivery_time") or "").strip())
        if (not isinstance(code, str) or not code.strip() or len(code) > 100
                or not isinstance(term, str) or not re.fullmatch("[A-Z]{3}", term) or not delay):
            continue
        days = int(delay[2])
        if not (1 <= int(delay[1] or days) <= days <= 365):
            continue
        rows.append(dict(label=plain(x.get("vendor_name") or code), amount=amount,
                         currency=currency, carrier_code=code, incoterm=term, days=days))
    return rows


def _check_totals(row, quote):
    # Reconstituer les montants à partir des hypothèses et du tarif en vigueur.
    try:
        form = Quote.model_validate({k: quote[k] for k in Quote.model_fields if k in quote})
        computed = calculate(row, form)
    except (ValueError, KeyError, TypeError, ArithmeticError):
        raise HTTPException(409, "Hypothèses du devis à vérifier.") from None
    fields = ("total_cents", "total_eur_cents", "unit_price_cents", "margin_cents",
              "subtotal_ht_cents", "tax_cents", "total_ttc_cents")
    require(all(type(quote.get(k)) is int and quote[k] == computed[k] for k in fields),
            "Montant ou marge du devis modifié.")


def _unpack_address(key, snap):
    try:
        cipher = Fernet(key)
        address = Address.model_validate_json(cipher.decrypt(snap["address"]["sealed"].encode()))
        shipment = json.loads(cipher.decrypt(snap["address"]["shipment"].encode()))
    except (InvalidToken, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(409, "Adresse chiffrée non vérifiable.") from None
    require(destination(address, snap["quote"]) == shipment, "Modification du destinataire ou du trajet.")
    return address, shipment


class Fulfillment:
    def __init__(self, catalog):
        self.catalog = catalog
        self.db = catalog.db
        self.cfg = catalog.cfg
        self.gateway = catalog.gateway

    async def estimate(self, row, data):
        require(data.postal_code not in {"97133", "97150"}, "Territoire non couvert.")
        if self.catalog.demo:
            return {"message": "Estimation fictive", "options": [
                {"label": "Transport simulé", "amount": "5.00", "currency": "EUR",
                 "carrier_code": "SIM", "incoterm": "DDP", "days": 14}]}
        res = await self.gateway.call(FREIGHT, {"destination_country": "GP", "product_id": int(row["product_id"]),
            "quantity": data.quantity, "zip_code": data.postal_code, "dispatch_location": "CN"}, "POST")
        choices = options(res, "GP")
        return {"message": "Estimation à valider" if choices else "Livraison à confirmer", "options": choices}

    async def _local_offer(self, row, generation):
        require(generation == await operational(self.db, self.cfg, purchase=True),
                "Suspension depuis la validation de la demande.")
        stored = await self.catalog.one(row["id"])
        require(stored["status"] == "published" and stored.get("rights_ok") and stored.get("compliance_ok")
                and (not stored.get("image") or stored.get("media_ok"))
                and (not stored.get("regulated", True) or stored.get("documents_ok"))
                and all(stored.get(k) == row.get(k) for k in (
                    "updated_at", "status", "account_id", "vendor_id", "supplier_id",
                    "sku_id", "product_id", "label", "unit", "quote")),
                "Publication, compte ou référence à confirmer.")
        quote = usable(stored)
        require(quote.get("all_included") is True, "Solde à réception non validé.")
        _check_totals(stored, quote)
        qty = quote["quantity"]
        prod = await self.db.products.find_one({"id": local_id(stored), "sale_model": MODEL,
            "vendor_id": self.cfg["vendor_id"], "alibaba_draft_id": stored["id"], "status": "ACTIVE"})
        require(prod and prod.get("sku") == "PAC-" + stored["id"].replace("-", "").upper()
                and prod.get("min_order_qty") == qty == prod.get("max_order_qty"),
                "Vendeur, quantité ou référence invalide.")
        zone = {"product_id": prod["id"], "zone_code": ZONE}
        tariff = await self.db.zone_prices.find_one({
            **zone, "price_ht_cents": quote["unit_price_cents"], "is_active": True})
        require(tariff, "Tarif du catalogue modifié.")
        stock = await self.db.zone_stocks.find_one(zone)
        require(stock and type(stock.get("quantity_available")) is int
                and type(stock.get("quantity_reserved")) is int
                and 0 <= stock["quantity_reserved"] <= stock["quantity_available"] - qty,
                "Stock de la zone insuffisant ou non vérifié.")
        return prod

    async def _supplier_variant(self, pid, sid, country):
        if country == "GP":
            return await self.catalog.source.variant(pid, sid)
        # Le prix et le stock de l'offre livrée en GP ne prouvent pas ceux du
        # premier trajet d'un groupage. Vérifier la desserte intérieure chinoise.
        require(country == "CN", "Pays de destination non vérifié.")
        details = extract(await self.gateway.call(INFO, {"query_req": {
            "product_id": int(pid), "ship_to_country": "CN", "language": "fr-FR", "currency": "USD"}}))
        stock = extract(await self.gateway.call(STOCK, {"inv_req": {
            "product_id": int(pid), "shipping_from": "CN", "ship_to": "CN"}}))
        matches = [r for r in normalize(pid, details, stock) if r["sku_id"] == sid]
        require(len(matches) == 1, "Variante non confirmée pour la livraison à l’entrepôt chinois.")
        return matches[0]

    async def verify(self, row, data):
        generation = await operational(self.db, self.cfg, purchase=True)
        await self._local_offer(row, generation)
        quote = row["quote"]
        address = destination(data, quote)
        country = address["country_code"]
        pid, sid, qty = row["product_id"], row["sku_id"], quote["quantity"]
        before = await self._supplier_variant(pid, sid, country)
        require(before.get("online") and all(before.get(k) == row.get(k)
                for k in ("product_id", "sku_id", "supplier_id", "unit", "label", "moq", "multiple"))
                and before["currency"] == quote["currency"]
                and unit_cost(before, qty) == Decimal(quote["product_price"]), "Stock, unité ou prix modifié.")
        shipment = {"product_id": int(pid), "sku_id": int(sid), "quantity": qty}
        response = await self.gateway.call(SHIP, {
            "e_company_id": row["supplier_id"], "destination_country": country,
            "address": {"country": {"code": country, "name": address["country"]},
                        "city": {"name": address["city"]}, "zip": address["zip"]},
            "logistics_product_list": [shipment], "dispatch_location": "CN"}, "POST")
        matches = [opt for opt in options(response, country) if opt["carrier_code"] == quote["carrier_code"]]
        require(len(matches) == 1, "Livraison à confirmer. Transporteur indisponible ou offre ambiguë.")
        opt = matches[0]
        require(opt["incoterm"] == quote["incoterm"] and opt["days"] <= quote["days"]
                and opt["currency"] in ("EUR", quote["currency"]),
                "Livraison à confirmer. Incoterm, délai ou devise modifié.")
        fx = Decimal("1") if opt["currency"] == "EUR" else Decimal(quote["rate"])
        require(cents(Decimal(opt["amount"]) * fx) == cents(quote["freight"]),
                "Livraison à confirmer. Le coût du transport a changé.")
        # Les lectures distantes peuvent durer. Recontrôler le catalogue et la suspension.
        prod = await self._local_offer(row, generation)
        return prod, address, generation

    async def snapshot(self, lot):
        order = await self.db.orders.find_one({"id": lot["order_id"], "primacop.vendor_id": self.cfg["vendor_id"]})
        require(order, "Commande client absente.")
        snap = order["primacop"]
        require(_digest(snap) == lot.get("digest") and lot.get("quote") == snap.get("quote")
                and lot.get("vendor_id") == self.cfg["vendor_id"]
                and all(lot.get(k) == snap.get(k) for k in (
                    "account_id", "supplier_id", "destination", "delivery_mode", "draft_id")),
                "Changement de l’offre ou du rattachement depuis la préparation.")
        lines = lot.get("items")
        require(isinstance(lines, list) and len(lines) == 1 and isinstance(lines[0], dict)
                and all(lines[0].get(k) == snap.get(k) for k in (
                    "product_id", "sku", "alibaba_product_id", "variant_id", "quantity")),
                "Ligne ou quantité du lot modifiée.")
        return snap

    async def requote(self, lot):
        snap = await self.snapshot(lot)
        row = await self.catalog.one(snap["draft_id"])
        data, shipment = _unpack_address(self.cfg["token_key"], snap)
        require(row["product_id"] == snap["alibaba_product_id"] and row["sku_id"] == snap["variant_id"]
                and row["supplier_id"] == snap["supplier_id"] and row["account_id"] == snap["account_id"]
                and row["quote"] == snap["quote"], "Rattachement ou devis modifié.")
        _, address, generation = await self.verify(row, data)
        require(generation == lot["generation"] and address == shipment,
                "Destination modifiée ou suspension depuis la préparation.")
        return row["quote"]

    async def send(self, lot):
        try:
            require(lot.get("status") == "sending" and lot.get("payment_status") == "paid"
                    and lot.get("reference") and lot["reference"] == lot.get("id"),
                    "Lot non confirmé ou non réglé.")
            snap = await self.snapshot(lot)
            _, address = _unpack_address(self.cfg["token_key"], snap)
            row = await self.catalog.one(snap["draft_id"])
            require(row["account_id"] == lot["account_id"] and row["quote"] == lot["quote"]
                    and row["product_id"] == snap["alibaba_product_id"] and row["sku_id"] == snap["variant_id"]
                    and row["supplier_id"] == snap["supplier_id"], "Identité, variante ou tarif modifié.")
            await self._local_offer(row, lot["generation"])
        except HTTPException:
            raise AlibabaError("forbidden", "Transmission bloquée. Recontrôlez le lot et le devis.") from None
        body = {"channel_refer_id": lot["reference"], "logistics_detail": {
            "carrier_code": lot["quote"]["carrier_code"], "dispatch_location": "CN",
            "shipment_address": address}, "product_list": [
                {"product_id": int(x["alibaba_product_id"]), "sku_id": x["variant_id"],
                 "quantity": str(x["quantity"])} for x in lot["items"]]}
        response = await self.gateway.call(CREATE, body, "POST")
        value = response.get("value") if isinstance(response, dict) else None
        trade_id = str(value.get("trade_id", "")) if isinstance(value, dict) else ""
        if not _TRADE_ID.fullmatch(trade_id):
            raise AlibabaError("uncertain", "Identifiant d’achat absent ou invalide. Rapprochement requis.", True)
        return {"alibaba_order_id": trade_id}

    async def tracking(self, lot):
        trade_id = str(lot.get("alibaba_order_id", ""))
        require(_TRADE_ID.fullmatch(trade_id) and lot.get("vendor_id") == self.cfg["vendor_id"]
                and lot["account_id"] == await self.catalog.account(), "Identifiant Alibaba à rapprocher.")
        result = await self.gateway.call(TRACK, {"trade_id": int(trade_id)})
        parcels = []
        states = {"DELIVERED": "delivered", "SIGNED": "delivered", "RETURNED": "returned",
                  "DELAYED": "delayed", "SHIPPED": "shipped"}
        for row in result.get("tracking_list") or []:
            require(isinstance(row, dict) and row.get("carrier") and row.get("tracking_number"),
                    "Données de suivi incomplètes.")
            code = str(row.get("current_event_code") or "").upper()
            parcels.append({"carrier": row["carrier"], "tracking_number": row["tracking_number"],
                            "status": states.get(code, "in_transit")})
        complete = sum(1 for p in parcels if p["status"] == "delivered")
        status = "delivered" if complete and complete == len(parcels) else "partial" if complete else "sent"
        return {"parcels": parcels, "status": status}
