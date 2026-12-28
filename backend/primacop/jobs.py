"""Traitements récupérables par balayage de la base, sans file d'envoi automatique."""
import asyncio
import logging
import os
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from .gateway import AlibabaError
from .orders_jobs import reconcile_sales
from .settings import audit, now, operational, stamp, require

log = logging.getLogger(__name__)


def interval():
    try:
        return max(5, min(55, int(os.getenv("ALIBABA_SYNC_MINUTES", "30"))))
    except ValueError:
        return 30


async def run_once(catalog, name, job, minutes, manual=False):
    """Le délai de garde excède le budget d'exécution de chaque passage."""
    leases = catalog.db.primacop_leases
    key = catalog.cfg["mode"] + ":" + name
    owner = uuid4().hex
    rule = {"_id": key, "until": {"$not": {"$gt": now()}}}
    if not manual:
        rule["next"] = {"$not": {"$gt": now()}}
    try:
        await leases.update_one(rule, {"$set": {"owner": owner, "until": now() + timedelta(minutes=5)}},
                                upsert=True)
    except DuplicateKeyError:
        if manual:
            raise HTTPException(409, "Une synchronisation est déjà en cours.") from None
        return None
    try:
        return await asyncio.wait_for(job(), timeout=240)
    finally:
        await leases.update_one({"_id": key, "owner": owner}, {
            "$set": {"until": now(), "next": now() + timedelta(minutes=minutes)}, "$unset": {"owner": ""}})


async def sync_catalog(catalog, actor, manual=True):
    cfg, db = catalog.cfg, catalog.db

    async def sync():
        generation = await operational(db, cfg)
        criteria = {"vendor_id": catalog.vendor, "account_id": await catalog.account(),
                    "status": {"$in": ["draft", "suspended"] if cfg["mode"] == "lecture" else
                               ["draft", "published", "suspended"]}}
        if not manual:
            criteria["status"] = "published"
        result = dict(updated=0, suspended=0, errors=0)
        rows = await catalog.rows.find(criteria).sort("stock_until", 1).limit(50).to_list(50)
        for row in rows:
            require(await operational(db, cfg) == generation, "Synchronisation interrompue.")
            try:
                if await catalog.sync_one(row):
                    result["updated"] += 1
                else:
                    result["suspended"] += 1
                    await audit(db, cfg, actor, "Offre suspendue", row["id"], "Contrôle requis",
                                "Prix, variante, disponibilité ou devis à réviser.")
            except (AlibabaError, HTTPException) as exc:
                result["errors"] += 1
                if row["status"] == "published":
                    await catalog.suspend(row["id"])
                    result["suspended"] += 1
                code = getattr(exc, "code", "contrôle")
                await audit(db, cfg, actor, "Actualisation impossible", row["id"], "Erreur", code)
                if code in ("quota", "permission", "reconnect"):
                    break
        await db.primacop_controls.update_one({"_id": cfg["mode"]}, {"$set": {"last_sync": stamp()}}, upsert=True)
        if rows or manual:
            await audit(db, cfg, actor, "Synchronisation", message=(
                f"{result['updated']} actualisées, {result['suspended']} suspendues, {result['errors']} erreurs."))
        return result

    try:
        return await run_once(catalog, "catalogue", sync, interval(), manual)
    except asyncio.TimeoutError:
        raise HTTPException(503, "Délai dépassé. La synchronisation reprendra au prochain passage.") from None


async def track(catalog, orders):
    db, cfg = catalog.db, catalog.cfg
    query = {"vendor_id": cfg["vendor_id"], "mode": "production",
             "status": {"$in": ["sent", "partial"]}, "alibaba_order_id": {"$ne": None}}
    for lot in await db.alibaba_lots.find(query).sort("polled_at", 1).limit(20).to_list(20):
        await db.alibaba_lots.update_one({"_id": lot["_id"]}, {"$set": {"polled_at": now()}})
        try:
            await orders.track(lot["id"], "Suivi automatique")
        except HTTPException:
            await audit(db, cfg, "Suivi automatique", "Suivi indisponible", lot["id"], "À vérifier")


async def indexes(db):
    await db.primacop_history.create_index([("mode", 1), ("at", -1)])
    await db.primacop_products.create_index([("vendor_id", 1), ("account_id", 1), ("stock_until", 1)])
    await db.alibaba_stripe_proofs.create_index("order_id")
    await db.alibaba_lots.create_index([("vendor_id", 1), ("status", 1), ("polled_at", 1)])
    await db.orders.create_index([("primacop.vendor_id", 1), ("primacop_next_check", 1)], sparse=True)


async def worker(catalog, orders):
    db, cfg = catalog.db, catalog.cfg
    try:
        await indexes(db)
    except Exception:
        log.warning("PRIMACOP — vérifier les index MongoDB")
    while True:
        jobs = [("jetons", lambda: run_once(catalog, "jetons", catalog.gateway.refresh_if_due, 10))]
        if cfg["mode"] == "production":
            jobs.extend([
                ("paiements", lambda: run_once(catalog, "paiements", lambda: reconcile_sales(db, cfg, orders), 5)),
                ("suivi", lambda: run_once(catalog, "suivi", lambda: track(catalog, orders), 60)),
                ("catalogue", lambda: sync_catalog(catalog, "Planificateur", manual=False)),
            ])
        for name, run in jobs:
            try:
                if name == "catalogue":
                    status = await catalog.gateway.status()
                    gate = await db.primacop_controls.find_one({"_id": cfg["mode"]}) or {}
                    if not status.get("connected") or gate.get("paused"):
                        continue
                await run()
            except Exception:
                log.warning("PRIMACOP — tâche différée (%s)", name)
                try:
                    await audit(db, cfg, "Planificateur", name, status="Erreur", message="Vérifier la liaison et les quotas.")
                except Exception:
                    log.warning("PRIMACOP — historique indisponible")
        await asyncio.sleep(60)
