"""Passerelles silencieuses avec la CMC (cmc.objectifscopoutremer.com), sécurisées par CENTRALE_SYNC_SECRET.

1) SSO entrant : GET /api/sso/login?token=<b64url(json)>.<hmac_sha256_hex>
   Le jeton CMC contient {"email":..., "name"?:..., "company"?:..., "tariff"?:..., "ts": <unix>}.
   Vérifié (signature + fraîcheur 10 min), le compte Centrale correspondant est connecté automatiquement.
2) Webhook comptable sortant : à chaque vente validée (commande CONFIRMED) ou adjudication payée
   (COOP'ACT remportée), POST JSON vers {CMC_BASE}/api/webhooks/centrale-sales avec la signature
   HMAC du corps dans l'en-tête X-Centrale-Signature (sha256=...).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from auth import create_access_token, set_auth_cookie
from core_deps import get_current_user
from db import get_database
from fastapi import Depends

logger = logging.getLogger(__name__)
cmc_router = APIRouter(prefix="/api", tags=["cmc-sync"])

CMC_BASE = os.environ.get("CMC_BASE_URL", "https://cmc.objectifscopoutremer.com")
CMC_SALES_WEBHOOK = f"{CMC_BASE}/api/webhooks/centrale-sales"
TOKEN_TTL_SECONDS = 600

_ADMIN_ROLES = {"oscop_super_admin", "kdm_b2b_admin", "oscop_compliance_admin", "admin", "SUPER_ADMIN", "ADMIN"}
_SPACE_BY_ROLE = {
    "vendor": "/espace-vendeur", "COOPER": "/espace-cooper", "EXPERT": "/espace-expert",
    "GERANT_LOLO_POINT": "/gerant", "DETAILLANT": "/espace-detaillant",
    "OPERATEUR_POS": "/pos", "TITULAIRE_PASS": "/pass",
}


def _secret() -> str:
    s = os.environ.get("CENTRALE_SYNC_SECRET", "")
    if not s:
        raise HTTPException(status_code=503, detail="Passerelle CMC non configurée")
    return s


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _verify_sso_token(token: str) -> dict:
    try:
        b64, sig = token.split(".", 1)
        expect = hmac.new(_secret().encode(), b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            raise ValueError("bad signature")
        payload = json.loads(_b64d(b64))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Jeton CMC invalide")
    if abs(time.time() - float(payload.get("ts") or 0)) > TOKEN_TTL_SECONDS:
        raise HTTPException(status_code=401, detail="Jeton CMC expiré — repartez de la CMC")
    if not payload.get("email"):
        raise HTTPException(status_code=401, detail="Jeton CMC incomplet (email manquant)")
    return payload


def _space_for(user: dict) -> str:
    if user.get("is_admin") or (user.get("role") or "") in _ADMIN_ROLES:
        return "/superadmin"
    return _SPACE_BY_ROLE.get(user.get("role") or "", "/espace-acheteur")


@cmc_router.get("/sso/login")
async def cmc_sso_login(token: str):
    """Connexion automatique d'un associé arrivant depuis la CMC (compte + tarif associé)."""
    payload = _verify_sso_token(token)
    db = get_database()
    email = str(payload["email"]).strip().lower()
    user = await db.users.find_one({"email": email})
    if not user:
        logger.warning("SSO CMC refusé — email inconnu: %s", email)
        raise HTTPException(status_code=403, detail="Aucun compte Centrale pour cet associé — contactez la coopérative.")
    if user.get("suspended"):
        raise HTTPException(status_code=403, detail="Compte suspendu — contactez la coopérative.")
    sync = {"cmc_synced_at": datetime.now(timezone.utc).isoformat(), "cmc_origin": True}
    if payload.get("tariff"):
        sync["cmc_tariff"] = str(payload["tariff"])[:60]
    if payload.get("company") and not user.get("company_name"):
        sync["company_name"] = str(payload["company"])[:120]
    await db.users.update_one({"id": user["id"]}, {"$set": sync})
    resp = RedirectResponse(url=f"/sso/cmc?next={_space_for(user)}", status_code=303)
    set_auth_cookie(resp, create_access_token({"sub": user["id"]}))
    logger.info("SSO CMC: %s connecté → %s", email, _space_for(user))
    return resp


async def notify_cmc_sale(*, invoice_ref: str, amount_ht: float, amount_tva: float, amount_ttc: float,
                          payment_method: str, buyer: dict, source: str) -> None:
    """Notification comptable vers la CMC (arrière-plan, journalisée dans cmc_sync_events)."""
    db = get_database()
    event = {
        "id": str(uuid.uuid4()), "kind": "SALE", "source": source, "invoice_ref": invoice_ref,
        "amount_ht": round(float(amount_ht), 2), "amount_tva": round(float(amount_tva), 2),
        "amount_ttc": round(float(amount_ttc), 2), "payment_method": payment_method,
        "buyer": {"email": buyer.get("email"), "name": buyer.get("name"),
                  "company": buyer.get("company")},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        body = json.dumps(event, ensure_ascii=False).encode()
        sig = hmac.new(_secret().encode(), body, hashlib.sha256).hexdigest()
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(CMC_SALES_WEBHOOK, content=body,
                             headers={"Content-Type": "application/json",
                                      "X-Centrale-Signature": f"sha256={sig}"})
        event["status"] = "SENT" if r.status_code < 300 else "FAILED"
        event["http_status"] = r.status_code
    except HTTPException as exc:
        event.update(status="FAILED", error=str(exc.detail))
    except Exception as exc:
        event.update(status="FAILED", error=str(exc)[:300])
        logger.warning("Webhook CMC vente %s échoué: %s", invoice_ref, exc)
    event["finished_at"] = datetime.now(timezone.utc).isoformat()
    await db.cmc_sync_events.insert_one(event)


def _sign_sso_payload(payload: dict) -> str:
    b64 = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode().rstrip("=")
    sig = hmac.new(_secret().encode(), b64.encode(), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


@cmc_router.get("/sso/to-cmc")
async def cmc_sso_to_cmc(user: dict = Depends(get_current_user)):
    """Retour vers la CMC sans reconnexion : jeton signé du compte courant, 303 vers la CMC."""
    token = _sign_sso_payload({
        "email": user.get("email"), "name": user.get("contact_name") or user.get("name"),
        "company": user.get("company_name"), "tariff": user.get("cmc_tariff"), "ts": time.time()})
    return RedirectResponse(url=f"{CMC_BASE}/sso/login?token={token}", status_code=303)


def schedule_cmc_sale(**kwargs) -> None:
    asyncio.create_task(notify_cmc_sale(**kwargs))
