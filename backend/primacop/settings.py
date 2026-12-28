"""Configuration privée. Une seule application acheteur par instance de centrale."""
import logging
import os
from uuid import uuid4
from datetime import datetime, timezone
from urllib.parse import urlsplit
from fastapi import HTTPException
from pymongo import ReturnDocument

SITE = "https://centrale.objectifscopoutremer.com"
CALLBACK = SITE + "/api/alibaba/callback"
ZONE = "GUADELOUPE"
MODEL = "PARTNER_DIRECT_SALE"


def now():
    return datetime.now(timezone.utc)


def stamp():
    return now().isoformat()


def valid_until(value):
    try:
        return datetime.fromisoformat(value) > now()
    except (ValueError, TypeError):
        return False


def flag(name):
    return os.getenv("ALIBABA_" + name, "").lower() == "true"


def config():
    mode = os.getenv("ALIBABA_MODE", "simulation")
    enabled = flag("ENABLED") and mode in {"simulation", "lecture", "production"}
    live = enabled and mode == "production"
    vendor = os.getenv("ALIBABA_PRIMACOP_VENDOR_ID", "").strip()
    return dict(enabled=enabled, mode=mode if enabled else "simulation",
                vendor_id="simulation" if mode == "simulation" else vendor,
                admin_ids=set(os.getenv("ALIBABA_ADMIN_IDS", "").replace(" ", "").split(",")) - {""},
                app_key=os.getenv("ALIBABA_APP_KEY", "506472"),
                app_secret=os.getenv("ALIBABA_APP_SECRET", ""),
                token_key=os.getenv("ALIBABA_TOKEN_KEY", ""),
                redirect_uri=os.getenv("ALIBABA_REDIRECT_URI", CALLBACK),
                preview_redirect_uri=os.getenv("ALIBABA_PREVIEW_REDIRECT_URI", "") if not live else "",
                publish=live and flag("PUBLISH_ENABLED"),
                order_create=live and flag("ORDER_CREATE_ENABLED"),
                transfers=live and flag("TRANSFERS_APPROVED"),
                order_verified=live and flag("ORDER_PERMISSION_VERIFIED"))


def origin(cfg):
    url = urlsplit(cfg["redirect_uri"])
    return f"{url.scheme}://{url.netloc}"


def trusted_auth(cfg):
    if cfg["enabled"] and cfg["mode"] != "simulation":
        require(len(os.getenv("JWT_SECRET_KEY", "").strip()) >= 32,
                "Authentification serveur à configurer.", 503)


def issues(cfg):
    if not cfg["enabled"]:
        return ["Module désactivé sur le serveur."]
    if cfg["mode"] == "simulation":
        return []
    missing = [k for k in ("vendor_id", "app_key", "app_secret", "token_key") if not cfg.get(k)]
    allowed = {CALLBACK}
    if cfg.get("preview_redirect_uri"):
        allowed.add(cfg["preview_redirect_uri"])
    if cfg["redirect_uri"] not in allowed or not cfg["redirect_uri"].startswith("https://"):
        missing.append("redirect_uri")
    return [f"Vérifier la configuration serveur ({name})." for name in missing]


def require(condition, detail, status=409):
    if not condition:
        raise HTTPException(status, detail)


async def active_vendor(db, cfg):
    v = await db.vendors.find_one({"id": cfg["vendor_id"], "status": "approved"},
                                  {"siret": 1, "id": 1})
    require(v and "".join(str(v.get("siret", "")).split()) == "43323070300020",
            "Le vendeur PRIMACOP doit être identifié et approuvé.")
    return v


async def operational(db, cfg, purchase=False):
    require(cfg["enabled"] and not issues(cfg), "Connecteur non configuré.", 503)
    state = await db.primacop_controls.find_one({"_id": cfg["mode"]}) or {}
    require(not state.get("paused"), "Connecteur suspendu.")
    if purchase:
        require(cfg["mode"] == "production" and cfg["order_create"] and cfg["order_verified"]
                and cfg["transfers"] and cfg["publish"], "Approvisionnement non activé.")
        await active_vendor(db, cfg)
    return state.get("generation", 0)


async def pause(db, cfg, value):
    changes = {"$set": {"paused": value}}
    if value:
        changes["$inc"] = {"generation": 1}
    doc = await db.primacop_controls.find_one_and_update({"_id": cfg["mode"]}, changes,
                                                        upsert=True, return_document=ReturnDocument.AFTER)
    return {"paused": doc["paused"]}


async def audit(db, cfg, actor, action, ref="", status="OK", message=""):
    event = {"action": action, "ref": str(ref or uuid4().hex)[:110], "at": stamp(), "actor": actor,
             "message": message[:240], "status": status, "mode": cfg["mode"]}
    await db.primacop_history.insert_one(event)
    if cfg["mode"] == "simulation":
        return
    try:
        # Conserver le détail dans le journal privé. Le journal partagé est agrégé.
        from connectors import base
        if base.db is db:
            await base.record_event(connector="alibaba_primacop", action=action, source="primacop_history",
                                    source_id=str(event["_id"]), status="ERROR" if status in
                                    ("Erreur", "À vérifier", "uncertain", "rejected", "error") else "SUCCESS")
    except Exception:
        logging.getLogger(__name__).warning("PRIMACOP — journal commun indisponible")
