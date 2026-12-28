"""Sourcing Buyer et normalisation stricte des réponses par variante."""
import html
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import Field

from .pricing import Form
from .settings import stamp, require

LIST = "/eco/buyer/product/check"
SEARCH = "/eco/buyer/product/search"
INFO = "/eco/buyer/product/description"
STOCK = "/eco/buyer/product/inventory"
FREIGHT = "/shipping/freight/calculate"
SHIP = "/order/freight/calculate"
CREATE = "/buynow/order/create"
TRACK = "/order/logistics/tracking/get"


class Variant(Form):
    product_id: str = Field(pattern=r"^[0-9]{1,22}$")
    sku_id: str = Field(pattern=r"^[0-9]{1,22}$")


class Import(Form):
    items: list[Variant] = Field(min_length=1, max_length=25)


class Edit(Form):
    title_fr: str = Field(max_length=220)
    description_fr: str = Field(max_length=8000)
    category_id: str = Field(max_length=100)
    image: str = Field(default="", max_length=2000)
    rights_ok: bool
    compliance_ok: bool
    media_ok: bool
    regulated: bool
    documents_ok: bool


def plain(value, limit=200):
    return " ".join(re.sub(r"<[^>]*>", " ", html.unescape(str(value or ""))[:18000]).split())[:limit]


def image_url(value):
    if isinstance(value, dict):
        value = value.get("url") or value.get("image_url")
    try:
        p = urlsplit(str(value or ""))
        if p.scheme == "https" and (p.hostname or "").endswith((".alicdn.com", ".alibaba.com",
                                                                ".objectifscopoutremer.com")) and not p.username:
            return str(value)[:2000]
    except ValueError:
        pass
    return ""


def integer(value, default=None):
    if str(value).isdecimal() and len(str(value)) < 12:
        return int(value)
    return default


def amount(value):
    try:
        n = Decimal(str(value))
        if n.is_finite() and 0 < n <= 10000000:
            return str(n)
    except InvalidOperation:
        pass
    return None


def extract(response, key="result_data"):
    result = response.get("result") or {}
    require(str(result.get("result_code", result.get("code", "200"))) in {"200", "0"} and
            key in result, "Réponse métier Alibaba à contrôler.", 502)
    return result[key]


def sample(pid):
    names = ["Boîte de rangement", "Pochette en coton", "Support de bureau",
             "Classeur à anneaux", "Panier tressé"]
    return [{"product_id": pid, "sku_id": f"{pid}01", "title": title, "description": "Exemple hors ligne.",
             "image": "", "supplier": "Fournisseur fictif", "supplier_id": "DEMO", "label": "Standard",
             "moq": 1, "multiple": 1, "stock": 25, "price": "20.00", "currency": "EUR",
             "unit": "piece", "tiers": [], "updated_at": stamp(), "online": True}
            for i, title in enumerate(names, 1) if pid == str(9000 + i)]


def normalize(pid, data, inventories):
    require(isinstance(data, dict) and str(data.get("product_id")) == pid, "Référence fournisseur incohérente.", 502)
    stock = {}
    for batch in inventories or []:
        if batch.get("shipping_from") == "CN":
            for entry in batch.get("inventory_list") or []:
                if str(entry.get("product_id", pid)) == pid:
                    stock[str(entry.get("sku_id"))] = integer(entry.get("inventory_count"))
    rows = []
    wholesaler = data.get("wholesale_trade") or {}
    supplier = data.get("supplier") or {}
    name = supplier.get("company_name") or supplier.get("name") if isinstance(supplier, dict) else supplier
    for sku in data.get("skus") or []:
        sku_id = str(sku.get("sku_id") or "")
        if not re.fullmatch(r"[0-9]{1,22}", sku_id):
            continue
        attributes = sku.get("sku_attr_list") or []
        currency = str(sku.get("cost_price_currency") or data.get("currency") or "")
        tiers = sorted([{"min": integer(t.get("min_quantity"), 1), "max": integer(t.get("max_quantity")),
                         "price": amount(t.get("price")), "currency": t.get("currency") or currency}
                        for t in (sku.get("ladder_price") or [])], key=lambda t: t["min"])
        price = amount(sku.get("cost_discount_price")) or amount(sku.get("cost_origin_price"))
        online = data.get("status") == "PRODUCT_ONLINE" and sku.get("status") == "NORMAL"
        rows.append(dict(product_id=pid, sku_id=sku_id, label=plain(" / ".join(
            f"{a.get('attr_name_desc','')} {a.get('attr_value_desc','')}" for a in attributes)),
            title=plain(data.get("title")), description=plain(data.get("description"), 7500),
            image=image_url(data.get("main_image")), supplier=plain(name),
            supplier_id=str(data.get("eCompanyId") or data.get("e_company_id") or ""),
            unit=plain(sku.get("unit") or wholesaler.get("unit_type"), 40),
            moq=integer(data.get("min_order_quantity")), multiple=integer(wholesaler.get("batch_number"), 1),
            price=price or (tiers[0]["price"] if tiers else None), tiers=tiers, currency=currency,
            stock=stock.get(sku_id) if online else 0, online=online, updated_at=stamp()))
    return rows


class Sourcing:
    def __init__(self, gateway, simulation):
        self.gateway = gateway
        self.simulation = simulation

    async def variants(self, pid):
        if self.simulation:
            return sample(pid)
        info = extract(await self.gateway.call(INFO, {"query_req": {
            "product_id": int(pid), "ship_to_country": "GP", "language": "fr-FR", "currency": "USD"}}))
        inv = extract(await self.gateway.call(STOCK, {"inv_req": {
            "product_id": int(pid), "shipping_from": "CN", "ship_to": "GP"}}))
        return normalize(pid, info, inv)

    async def variant(self, pid, sid):
        for row in await self.variants(pid):
            if row["sku_id"] == sid:
                return row
        raise HTTPException(409, "Variante indisponible.")

    async def search(self, q="", index=0):
        q = q.strip()
        if self.simulation:
            rows = [sample(str(i))[0] for i in range(9001, 9006)]
            rows = [r for r in rows if q.casefold() in (r["title"] + " " + r["product_id"]).casefold()]
            return {"items": rows if not index else [], "total": len(rows)}
        if q.isdecimal():
            require(len(q) <= 22, "Identifiant incorrect.", 422)
            ids, total = [q], 1
        elif q:
            response = await self.gateway.call(SEARCH, {"param0": {
                "size": 5, "index": index + 1, "keyword": q, "shipToCountry": "GP", "shipFrom": "CN",
                "language": "fr", "currency": "USD", "productType": "crossborder", "searchScope": "dropshipping"}})
            data = extract(response, "data")
            ids = [row["product_id"] for row in data.get("products", [])]
            total = integer(data.get("pagination", {}).get("total_product_count"), len(ids))
        else:
            response = await self.gateway.call(LIST, {"query_req": {
                "index": index, "size": 5, "product_type": "crossborder"}})
            ids = extract(response) or []
            total = integer(response["result"].get("result_total"), len(ids))
        rows = []
        for pid in ids[:5]:
            if re.fullmatch(r"[0-9]{1,22}", str(pid)):
                rows.extend(await self.variants(str(pid)))
        return {"items": rows, "total": total}
