"""Spot vidéo POP'S (option payante en crédits COOP'ACT) + validation admin avant diffusion."""
import logging
import math
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from db import get_database
from lolodrive_helpers import require_admin, require_roles
from routes_spots import get_object, put_object, _probe_duration_ms, MAX_BYTES, APP_PREFIX

logger = logging.getLogger(__name__)
pops_spot_router = APIRouter(prefix="/api", tags=["pops-spot"])

PRICING_KEY = "pops_spot_pricing"
DEFAULT_PRICING = {"credits_per_unit": 30, "unit_seconds": 30}


async def _pricing(db) -> dict:
    doc = await db.settings.find_one({"key": PRICING_KEY}, {"_id": 0, "value": 1})
    return {**DEFAULT_PRICING, **((doc or {}).get("value") or {})}


def _cost(pricing: dict, duration_ms: int) -> int:
    units = max(1, math.ceil((duration_ms / 1000) / pricing["unit_seconds"]))
    return units * pricing["credits_per_unit"]


@pops_spot_router.get("/pops-spot/status")
async def pops_spot_status(user: dict = Depends(require_roles("DETAILLANT"))):
    db = get_database()
    pricing = await _pricing(db)
    acc = await db.auction_accounts.find_one({"user_id": user["id"]}, {"_id": 0, "credits": 1})
    spot = await db.pops_spots.find_one(
        {"user_id": user["id"], "status": "ACTIVE", "is_deleted": {"$ne": True}},
        {"_id": 0}, sort=[("created_at", -1)])
    if not spot:
        spot = await db.pops_spots.find_one(
            {"user_id": user["id"], "is_deleted": {"$ne": True}}, {"_id": 0}, sort=[("created_at", -1)])
    if spot:
        spot["url"] = f"/api/pops-spot/video/{spot['id']}" if spot["status"] == "ACTIVE" else None
    return {"pricing": pricing, "credits": (acc or {}).get("credits", 0), "spot": spot}


@pops_spot_router.post("/pops-spot/upload")
async def pops_spot_upload(file: UploadFile, user: dict = Depends(require_roles("DETAILLANT"))):
    name = (file.filename or "spot.mp4").lower()
    if not name.endswith((".mp4", ".webm", ".mov")):
        raise HTTPException(status_code=400, detail="Format non pris en charge — joignez une vidéo MP4.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Fichier vide")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Vidéo trop volumineuse (max 60 Mo).")
    tmp = f"/tmp/pops_probe_{uuid.uuid4().hex[:8]}.mp4"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        duration_ms = await run_in_threadpool(_probe_duration_ms, tmp)
    except ValueError:
        os.remove(tmp)
        raise HTTPException(status_code=400, detail="Vidéo illisible — exportez-la en MP4 (H.264).")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    db = get_database()
    pricing = await _pricing(db)
    cost = _cost(pricing, duration_ms)
    acc = await db.auction_accounts.find_one_and_update(
        {"user_id": user["id"], "credits": {"$gte": cost}},
        {"$inc": {"credits": -cost}})
    if not acc:
        cur = await db.auction_accounts.find_one({"user_id": user["id"]}, {"_id": 0, "credits": 1})
        raise HTTPException(status_code=402, detail=(
            f"Crédits insuffisants — ce spot de {duration_ms // 1000} s coûte {cost} crédits "
            f"({pricing['credits_per_unit']} cr / {pricing['unit_seconds']} s). Solde : "
            f"{(cur or {}).get('credits', 0)}."))
    storage_path = f"{APP_PREFIX}/pops-spots/{user['id']}_{uuid.uuid4().hex[:8]}.mp4"
    try:
        await run_in_threadpool(put_object, storage_path, data, "video/mp4")
    except Exception as exc:
        await db.auction_accounts.update_one({"user_id": user["id"]}, {"$inc": {"credits": cost}})
        logger.error("Upload spot POP'S %s échoué, crédits remboursés: %s", user["id"], exc)
        raise HTTPException(status_code=502, detail="Stockage indisponible — réessayez dans un instant (aucun crédit débité).")
    now = datetime.now(timezone.utc).isoformat()
    spot = {"id": str(uuid.uuid4()), "user_id": user["id"], "storage_path": storage_path,
            "duration_ms": duration_ms, "credits_charged": cost, "original_filename": file.filename,
            "status": "PENDING", "is_deleted": False, "created_at": now}
    await db.pops_spots.insert_one(spot)
    await db.auction_credit_ledger.insert_one({
        "id": str(uuid.uuid4()), "user_id": user["id"], "type": "SPOT_POPS", "amount": -cost,
        "label": f"Spot vidéo boutique ({duration_ms // 1000} s)", "created_at": now})
    logger.info("Spot POP'S %s téléversé par %s — %d crédits", spot["id"], user["email"], cost)
    return {"ok": True, "spot_id": spot["id"], "credits_charged": cost,
            "credits_left": acc["credits"] - cost, "status": "PENDING"}


@pops_spot_router.get("/pops-spot/public/{user_id}")
async def pops_spot_public(user_id: str):
    """Spot actif d'une boutique POP'S (page publique)."""
    db = get_database()
    spot = await db.pops_spots.find_one(
        {"user_id": user_id, "status": "ACTIVE", "is_deleted": {"$ne": True}},
        {"_id": 0, "id": 1, "duration_ms": 1}, sort=[("created_at", -1)])
    if not spot:
        return {"spot": None}
    return {"spot": {"url": f"/api/pops-spot/video/{spot['id']}", "duration_ms": spot["duration_ms"]}}


async def _stream_spot(spot, range_header: str | None):
    from fastapi.responses import Response
    data, ctype = await run_in_threadpool(get_object, spot["storage_path"])
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=3600"}
    if range_header:
        try:
            unit, span = range_header.split("=")
            start_s, end_s = span.split("-")
            start, end = int(start_s), min(int(end_s) if end_s else len(data) - 1, len(data) - 1)
            if unit == "bytes" and 0 <= start <= end:
                headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
                return Response(content=data[start:end + 1], status_code=206, media_type=ctype, headers=headers)
        except ValueError:
            pass
    return Response(content=data, media_type=ctype, headers=headers)


@pops_spot_router.post("/pops-spot/{spot_id}/view")
async def pops_spot_view(spot_id: str):
    """Compteur de lectures (appelé à l'ouverture de la modale spot sur la boutique)."""
    db = get_database()
    await db.pops_spots.update_one(
        {"id": spot_id, "status": "ACTIVE"},
        {"$inc": {"views": 1}, "$set": {"last_viewed_at": datetime.now(timezone.utc).isoformat()}})
    return {"ok": True}


@pops_spot_router.get("/pops-spot/video/{spot_id}")
async def pops_spot_video(spot_id: str, request: Request):
    db = get_database()
    spot = await db.pops_spots.find_one({"id": spot_id, "status": "ACTIVE", "is_deleted": {"$ne": True}},
                                        {"_id": 0, "storage_path": 1})
    if not spot:
        raise HTTPException(status_code=404, detail="Spot introuvable ou non diffusé")
    return await _stream_spot(spot, request.headers.get("range"))


@pops_spot_router.get("/admin/pops-spots")
async def admin_pops_spots(admin: dict = Depends(require_admin)):
    db = get_database()
    spots = await db.pops_spots.find({"is_deleted": {"$ne": True}}, {"_id": 0}).sort("created_at", -1).to_list(50)
    for s in spots:
        u = await db.users.find_one({"id": s["user_id"]}, {"_id": 0, "company_name": 1, "email": 1})
        s["detaillant"] = u or {}
    pricing = await _pricing(db)
    return {"spots": spots, "pricing": pricing}


@pops_spot_router.get("/admin/pops-spots/{spot_id}/video")
async def admin_pops_spot_video(spot_id: str, admin: dict = Depends(require_admin)):
    """Prévisualisation admin d'un spot en attente de validation."""
    db = get_database()
    spot = await db.pops_spots.find_one({"id": spot_id}, {"_id": 0, "storage_path": 1})
    if not spot:
        raise HTTPException(status_code=404, detail="Spot introuvable")
    return await _stream_spot(spot, None)


@pops_spot_router.post("/admin/pops-spots/{spot_id}/validate")
async def admin_pops_spot_validate(spot_id: str, admin: dict = Depends(require_admin)):
    db = get_database()
    res = await db.pops_spots.update_one(
        {"id": spot_id, "status": "PENDING"},
        {"$set": {"status": "ACTIVE", "validated_by": admin.get("email"),
                  "validated_at": datetime.now(timezone.utc).isoformat()}})
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Spot introuvable ou déjà traité")
    return {"ok": True, "status": "ACTIVE"}


@pops_spot_router.post("/admin/pops-spots/{spot_id}/reject")
async def admin_pops_spot_reject(spot_id: str, reason: str = Body("", embed=True),
                                 admin: dict = Depends(require_admin)):
    """Refus + remboursement intégral des crédits."""
    db = get_database()
    spot = await db.pops_spots.find_one({"id": spot_id, "status": "PENDING"}, {"_id": 0})
    if not spot:
        raise HTTPException(status_code=404, detail="Spot introuvable ou déjà traité")
    now = datetime.now(timezone.utc).isoformat()
    await db.pops_spots.update_one({"id": spot_id}, {"$set": {
        "status": "REJECTED", "rejected_by": admin.get("email"), "rejected_at": now,
        "reject_reason": (reason or "")[:200]}})
    await db.auction_accounts.update_one({"user_id": spot["user_id"]},
                                         {"$inc": {"credits": spot["credits_charged"]}})
    await db.auction_credit_ledger.insert_one({
        "id": str(uuid.uuid4()), "user_id": spot["user_id"], "type": "SPOT_POPS_REFUND",
        "amount": spot["credits_charged"], "label": "Remboursement spot vidéo refusé", "created_at": now})
    return {"ok": True, "status": "REJECTED", "refunded": spot["credits_charged"]}


@pops_spot_router.put("/admin/pops-spot/pricing")
async def admin_pops_spot_pricing(body: dict = Body(...), admin: dict = Depends(require_admin)):
    credits_per_unit = int(body.get("credits_per_unit") or 0)
    unit_seconds = int(body.get("unit_seconds") or 0)
    if credits_per_unit < 1 or unit_seconds < 5:
        raise HTTPException(status_code=400, detail="Tarif invalide (crédits ≥ 1, tranche ≥ 5 s)")
    db = get_database()
    value = {"credits_per_unit": credits_per_unit, "unit_seconds": unit_seconds}
    await db.settings.update_one({"key": PRICING_KEY},
                                 {"$set": {"key": PRICING_KEY, "value": value}}, upsert=True)
    return {"ok": True, "pricing": value}
