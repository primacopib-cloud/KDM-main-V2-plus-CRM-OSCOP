"""Importations privées. Les références du catalogue B2B sont distinctes des données fournisseur."""
import uuid
from decimal import Decimal
from datetime import timedelta
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from .pricing import calculate, unit_cost
from .products import Sourcing, image_url, plain
from .settings import ZONE, MODEL, stamp, require, active_vendor, operational, now, valid_until

NAMESPACE = uuid.UUID("cc92c8a9-0902-4c62-9eaa-92bfacfd6820")


def local_id(row):
    return "pac-" + row["id"]


def fresh(row):
    return bool(row.get("online") and valid_until(row.get("stock_until")))


def usable(row):
    q = row.get("quote") or {}
    require(fresh(row) and valid_until(q.get("expires_at")), "Actualisez le stock et le devis.")
    require(q["validated"] and unit_cost(row, q["quantity"]) == Decimal(q["product_price"])
            and row["currency"] == q["currency"], "Le tarif fournisseur a changé.")
    return q


def safe_edit(edit):
    fields = edit.model_dump()
    fields["title_fr"] = plain(edit.title_fr, 220)
    fields["description_fr"] = plain(edit.description_fr, 8000)
    require(not edit.image or image_url(edit.image), "Image HTTPS du fournisseur ou de la centrale requise.")
    return fields


class Catalog:
    def __init__(self, db, cfg, gateway):
        self.db = db
        self.cfg = cfg
        self.gateway = gateway
        self.demo = cfg["mode"] == "simulation"
        self.source = Sourcing(gateway, self.demo)
        self.rows = db.primacop_sim_products if self.demo else db.primacop_products
        self.vendor = cfg["vendor_id"]

    async def account(self):
        if self.demo:
            return "DEMO"
        state = await self.gateway.status()
        require(state.get("connected") and state.get("account_ref"), "Reconnectez PRIMACOP.")
        return state["account_ref"]

    async def categories(self):
        if self.demo:
            return [{"id": "test", "name": "Démonstration"}]
        return await self.db.categories.find({"is_active": True}, {"name": 1, "id": 1, "_id": 0}).to_list(500)

    async def all(self):
        query = {"vendor_id": self.vendor, "account_id": await self.account()}
        rows = await self.rows.find(query, {"_id": 0}).sort("updated_at", -1).to_list(500)
        return {"items": rows, "categories": await self.categories()}

    async def one(self, key):
        row = await self.rows.find_one({"_id": key, "vendor_id": self.vendor, "account_id": await self.account()}, {"_id": 0})
        require(row, "Importation introuvable.", 404)
        return row

    async def load(self, entries):
        account = await self.account()
        result = []
        for obj in entries:
            row = await self.source.variant(obj.product_id, obj.sku_id)
            key = str(uuid.uuid5(NAMESPACE, "|".join([self.vendor, account, obj.product_id, obj.sku_id])))
            row.update(id=key, account_id=account, vendor_id=self.vendor, status="draft",
                       title_fr=row["title"], description_fr=row["description"], category_id="",
                       regulated=True, source_image=row["image"], stock_until=(now() + timedelta(hours=1)).isoformat())
            try:
                await self.rows.update_one({"_id": key}, {"$setOnInsert": row}, upsert=True)
            except DuplicateKeyError:
                pass
            result.append(await self.one(key))
        return {"items": result}

    async def revise(self, row, fields):
        require(row["status"] not in {"publishing", "published"}, "Suspendez cette offre avant modification.")
        result = await self.rows.update_one({"_id": row["id"], "vendor_id": self.vendor,
                                             "updated_at": row["updated_at"], "status": row["status"]},
                                            {"$set": {**fields, "updated_at": stamp()}})
        require(result.matched_count, "Offre modifiée simultanément. Actualisez.")
        return await self.one(row["id"])

    async def quote(self, key, data):
        row = await self.one(key)
        require(fresh(row), "Actualisez le stock avant de calculer le prix.")
        return await self.revise(row, {"quote": calculate(row, data)})

    async def suspend(self, key):
        row = await self.one(key)
        require(self.cfg["mode"] != "lecture" or row["status"] not in {"published", "publishing"},
                "Offre commerciale inaccessible en lecture seule.")
        await self.rows.update_one({"_id": key}, {"$set": {"status": "suspended", "updated_at": stamp()}})
        if not self.demo and self.cfg["mode"] == "production":
            await self.db.products.update_one(
                {"id": local_id(row), "vendor_id": self.vendor, "alibaba_draft_id": key},
                {"$set": {"status": "OUT_OF_STOCK"}})
            await self.db.zone_prices.update_one({"product_id": local_id(row), "zone_code": ZONE},
                                                 {"$set": {"is_active": False}})
        return await self.one(key)

    async def publish(self, key):
        row = await self.one(key)
        q = usable(row)
        require(row["status"] in {"draft", "suspended"} and row.get("title_fr")
                and row.get("rights_ok") and row.get("compliance_ok")
                and (not row.get("image") or row.get("media_ok"))
                and (not row.get("regulated", True) or row.get("documents_ok"))
                and row.get("supplier_id"), "Complétez la fiche et ses validations.")
        require(row["category_id"] in [c["id"] for c in await self.categories()], "Catégorie invalide.")
        if self.demo:
            return await self.revise(row, {"status": "published"})
        require(self.cfg["mode"] == "production" and self.cfg["publish"], "Publication désactivée.")
        await active_vendor(self.db, self.cfg)
        require(row["account_id"] == await self.account(), "Compte acheteur différent.")
        require(q.get("all_included"), "Vérifiez les frais inclus et l’absence de solde à réception.")
        require(q.get("carrier_code"), "Code du transporteur manquant.")
        units = {"piece": "PIECE", "pieces": "PIECE", "pcs": "PIECE", "kg": "KG",
                 "carton": "CARTON", "cartons": "CARTON", "litre": "LITRE", "palette": "PALETTE"}
        unit = units.get(row["unit"].lower())
        require(unit, "Conditionnement à valider avant publication.")
        updated = await self.revise(row, {"status": "publishing"})
        pid = local_id(row)
        sku = "PAC-" + key.replace("-", "").upper()
        try:
            target = {"_id": pid, "id": pid, "vendor_id": self.vendor, "alibaba_draft_id": key}
            await self.db.products.update_one(target, {"$set": {
                "sku": sku, "name": row["title_fr"], "description": row["description_fr"],
                "category_id": row["category_id"], "unit": unit, "unit_quantity": 1,
                "min_order_qty": q["quantity"], "max_order_qty": q["quantity"],
                "image_url": row.get("image") or None, "sale_model": MODEL,
                "seller_name": "PRIMACOP INTERNATIONAL BUSINESS (KDMARCHÉ)", "supplier_id": self.vendor,
                "pro_only": True, "visitor_visible": False, "status": "DRAFT",
                "logistics": {"delivery_type": "Livraison sur devis validé", "incoterm": q["incoterm"],
                              "available_zones": [ZONE]}, "incoterms": {ZONE: [q["incoterm"]]},
                "countries": ["GP"], "updated_at": now()}, "$setOnInsert": {"created_at": now()}}, upsert=True)
            zone = {"_id": pid, "product_id": pid, "zone_code": ZONE}
            await self.db.zone_stocks.update_one(zone, {"$set": {"quantity_available": row["stock"],
                "id": pid, "updated_at": now()}, "$setOnInsert": {"quantity_reserved": 0}}, upsert=True)
            await self.db.zone_prices.update_one(zone, {"$set": {"id": pid, "is_active": True,
                "price_ht_cents": q["unit_price_cents"], "price_type": "STANDARD", "updated_at": now()}},
                upsert=True)
            await operational(self.db, self.cfg)
            done = await self.rows.update_one({"_id": key, "updated_at": updated["updated_at"],
                                                "status": "publishing"}, {"$set": {"status": "published"}})
            require(done.matched_count, "Publication interrompue.")
            await self.db.products.update_one(target, {"$set": {"status": "ACTIVE"}})
            require((await self.one(key))["status"] == "published", "Publication suspendue.")
        except Exception:
            await self.suspend(key)
            raise
        return await self.one(key)

    async def sync_one(self, row):
        require(row["account_id"] == await self.account(), "Compte incompatible.")
        require(self.cfg["mode"] != "lecture" or row["status"] not in {"published", "publishing"},
                "Offre commerciale inaccessible en lecture seule.")
        current = await self.source.variant(row["product_id"], row["sku_id"])
        fields = {k: current[k] for k in ("price", "currency", "tiers", "stock", "online", "multiple", "moq")}
        fields.update(updated_at=stamp(), stock_until=(now() + timedelta(hours=1)).isoformat())
        changed = any(current[k] != row.get(k) for k in ("supplier_id", "label", "unit"))
        if changed:
            fields.update(online=False, compliance_ok=False, stock=0)
        if row.get("quote"):
            try:
                usable({**row, **fields})
            except HTTPException:
                fields["quote"] = None
        if changed or "quote" in fields:
            await self.suspend(row["id"])
            await self.rows.update_one({"_id": row["id"]}, {"$set": fields})
            return False
        result = await self.rows.update_one({"_id": row["id"], "updated_at": row["updated_at"],
                                             "status": {"$ne": "publishing"}}, {"$set": fields})
        if result.matched_count and row["status"] == "published" and self.cfg["mode"] == "production":
            await self.db.zone_stocks.update_one({"_id": local_id(row)}, {"$set": {
                "quantity_available": current["stock"] or 0, "updated_at": now()}})
        return True
