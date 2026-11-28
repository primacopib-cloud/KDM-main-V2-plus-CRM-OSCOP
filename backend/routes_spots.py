"""Studio Spots vidéo : configuration publique + remplacement par téléversement (Super Admin).

Les spots téléversés sont stockés dans Emergent Object Storage (jamais sur le pod) et servis
publiquement via GET /api/spots/video/{slot} (avec support Range pour la lecture vidéo).
"""
import logging
import os
import uuid
from datetime import datetime, timezone

import requests
from fastapi import APIRouter, Body, Depends, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from db import get_database
from lolodrive_helpers import require_admin

logger = logging.getLogger(__name__)
spots_router = APIRouter(prefix="/api", tags=["spots"])

MAX_BYTES = 60 * 1024 * 1024  # 60 Mo
APP_PREFIX = "kdmarche"

SPOT_SLOTS = {
    "main": {"label": "Spot principal (/particuliers)",
             "default": {"url": "/api/uploads/videos/lolospot_mascotte_web.mp4", "duration_ms": 10030}},
    "story": {"label": "Story verticale 9:16",
              "default": {"url": "/api/uploads/videos/lolospot_mascotte_story.mp4", "duration_ms": 10030}},
    "offre": {"label": "Offre du mois (16:9)",
              "default": {"url": "/api/uploads/videos/lolospot_offre_15s.mp4", "duration_ms": 16020}},
    "offre_story": {"label": "Offre du mois story (9:16)",
                    "default": {"url": "/api/uploads/videos/lolospot_offre_15s_story.mp4", "duration_ms": 16020}},
}

STORAGE_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
STORAGE_URL = STORAGE_BASE.rstrip("/") + "/objstore/api/v1/storage"
_storage_key = None


def init_storage(force: bool = False) -> str:
    global _storage_key
    if _storage_key and not force:
        return _storage_key
    resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": os.environ["EMERGENT_LLM_KEY"]}, timeout=30)
    resp.raise_for_status()
    _storage_key = resp.json()["storage_key"]
    return _storage_key


def put_object(path: str, data: bytes, content_type: str) -> dict:
    key = init_storage()
    resp = requests.put(f"{STORAGE_URL}/objects/{path}",
                        headers={"X-Storage-Key": key, "Content-Type": content_type},
                        data=data, timeout=120)
    if resp.status_code == 404:
        key = init_storage(force=True)
        resp = requests.put(f"{STORAGE_URL}/objects/{path}",
                            headers={"X-Storage-Key": key, "Content-Type": content_type},
                            data=data, timeout=120)
    resp.raise_for_status()
    return resp.json()


def get_object(path: str) -> tuple:
    key = init_storage()
    resp = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=120)
    if resp.status_code == 404:
        key = init_storage(force=True)
        resp = requests.get(f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": key}, timeout=120)
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "video/mp4")


def _probe_duration_ms(path: str) -> int:
    import re
    import subprocess
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if not m:
        raise ValueError("durée illisible")
    return int(((int(m.group(1)) * 60 + int(m.group(2))) * 60 + float(m.group(3))) * 1000)


@spots_router.get("/spots/config")
async def spots_config():
    """Configuration publique des spots (valeurs par défaut + remplacements admin actifs).

    Un remplacement peut être programmé (starts_at/ends_at ISO) : hors fenêtre, la version
    standard est servie et le spot personnalisé reste marqué « programmé ».
    """
    db = get_database()
    overrides = await db.spot_config.find(
        {"is_deleted": {"$ne": True}},
        {"_id": 0, "slot": 1, "duration_ms": 1, "updated_at": 1, "updated_by": 1,
         "starts_at": 1, "ends_at": 1}).to_list(10)
    by_slot = {o["slot"]: o for o in overrides}
    now = datetime.now(timezone.utc).isoformat()
    out = {}
    for slot, meta in SPOT_SLOTS.items():
        o = by_slot.get(slot)
        in_window = bool(o) and (not o.get("starts_at") or o["starts_at"] <= now) \
            and (not o.get("ends_at") or o["ends_at"] >= now)
        scheduled = bool(o) and not in_window
        out[slot] = {"label": meta["label"],
                     "url": f"/api/spots/video/{slot}" if in_window else meta["default"]["url"],
                     "duration_ms": (o or meta["default"])["duration_ms"] if in_window else meta["default"]["duration_ms"],
                     "custom": bool(o), "scheduled": scheduled,
                     "starts_at": (o or {}).get("starts_at"), "ends_at": (o or {}).get("ends_at"),
                     "updated_at": (o or {}).get("updated_at"), "updated_by": (o or {}).get("updated_by")}
    return {"slots": out}


@spots_router.get("/spots/video/{slot}")
async def stream_spot(slot: str, request: Request):
    """Diffuse publiquement le spot téléversé (support Range pour la lecture vidéo)."""
    if slot not in SPOT_SLOTS:
        raise HTTPException(status_code=404, detail="Spot inconnu")
    db = get_database()
    doc = await db.spot_config.find_one({"slot": slot, "is_deleted": {"$ne": True}},
                                        {"_id": 0, "storage_path": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Aucun spot personnalisé — version standard en ligne")
    data, ctype = await run_in_threadpool(get_object, doc["storage_path"])
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=3600"}
    rng = request.headers.get("range")
    if rng:
        try:
            unit, span = rng.split("=")
            start_s, end_s = span.split("-")
            start = int(start_s)
            end = int(end_s) if end_s else len(data) - 1
            end = min(end, len(data) - 1)
            if unit == "bytes" and 0 <= start <= end:
                headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
                headers["Content-Length"] = str(end - start + 1)
                return Response(content=data[start:end + 1], status_code=206,
                                media_type=ctype, headers=headers)
        except ValueError:
            pass
    headers["Content-Length"] = str(len(data))
    return Response(content=data, media_type=ctype, headers=headers)


@spots_router.post("/admin/spots/{slot}")
async def upload_spot(slot: str, file: UploadFile, admin: dict = Depends(require_admin)):
    if slot not in SPOT_SLOTS:
        raise HTTPException(status_code=404, detail="Emplacement de spot inconnu")
    name = (file.filename or "spot.mp4").lower()
    if not name.endswith((".mp4", ".webm", ".mov")):
        raise HTTPException(status_code=400, detail="Format non pris en charge — joignez une vidéo MP4 (ou WebM/MOV).")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Fichier vide")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Vidéo trop volumineuse (max 60 Mo — compressez-la ou raccourcissez-la).")
    tmp = f"/tmp/spot_probe_{uuid.uuid4().hex[:8]}.mp4"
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
    storage_path = f"{APP_PREFIX}/spots/{slot}_{uuid.uuid4().hex[:8]}.mp4"
    try:
        await run_in_threadpool(put_object, storage_path, data, "video/mp4")
    except Exception as exc:
        logger.error("Upload spot %s vers object storage échoué: %s", slot, exc)
        raise HTTPException(status_code=502, detail="Stockage indisponible — réessayez dans un instant.")
    db = get_database()
    old = await db.spot_config.find_one({"slot": slot, "is_deleted": {"$ne": True}}, {"_id": 0})
    if old:
        await db.spot_config.update_one({"id": old["id"]}, {"$set": {"is_deleted": True}})
    await db.spot_config.insert_one({
        "id": str(uuid.uuid4()), "slot": slot, "storage_path": storage_path,
        "duration_ms": duration_ms, "original_filename": file.filename, "is_deleted": False,
        "updated_by": admin.get("email"), "updated_at": datetime.now(timezone.utc).isoformat()})
    logger.info("Spot %s remplacé par %s (%d ms)", slot, admin.get("email"), duration_ms)
    return {"ok": True, "slot": slot, "url": f"/api/spots/video/{slot}", "duration_ms": duration_ms}


@spots_router.put("/admin/spots/{slot}/window")
async def set_spot_window(slot: str, body: dict = Body(...), admin: dict = Depends(require_admin)):
    """Programmation : fenêtre de diffusion d'un spot personnalisé (dates ISO, vides = permanent)."""
    if slot not in SPOT_SLOTS:
        raise HTTPException(status_code=404, detail="Emplacement de spot inconnu")
    starts_at = (body.get("starts_at") or "").strip() or None
    ends_at = (body.get("ends_at") or "").strip() or None
    for label, v in (("début", starts_at), ("fin", ends_at)):
        if v:
            try:
                datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Date de {label} invalide (format ISO attendu)")
    if starts_at and ends_at and ends_at <= starts_at:
        raise HTTPException(status_code=400, detail="La fin doit être après le début")
    db = get_database()
    res = await db.spot_config.update_one(
        {"slot": slot, "is_deleted": {"$ne": True}},
        {"$set": {"starts_at": starts_at, "ends_at": ends_at}})
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Aucun spot personnalisé sur cet emplacement — téléversez-en un d'abord")
    return {"ok": True, "slot": slot, "starts_at": starts_at, "ends_at": ends_at}


@spots_router.delete("/admin/spots/{slot}")
async def reset_spot(slot: str, admin: dict = Depends(require_admin)):
    """Soft-delete du remplacement : retour à la version standard du spot."""
    if slot not in SPOT_SLOTS:
        raise HTTPException(status_code=404, detail="Emplacement de spot inconnu")
    db = get_database()
    res = await db.spot_config.update_many(
        {"slot": slot, "is_deleted": {"$ne": True}}, {"$set": {"is_deleted": True}})
    return {"ok": True, "slot": slot, "reverted": res.modified_count,
            "url": SPOT_SLOTS[slot]["default"]["url"]}
