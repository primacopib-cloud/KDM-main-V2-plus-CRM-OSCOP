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


# === SSO externe cmc-centrale.v1 — code à usage unique + state signé =============
# La CMC appelle GET /sso/start (frontend) → le navigateur est redirigé ici vers
# GET /api/sso/start : la Centrale demande un `code` à usage unique à la CMC (server→server),
# mémorise un `state` HMAC (anti-CSRF) + la cible `next`, puis 303 vers la page d'autorisation CMC.
# La CMC authentifie son utilisateur puis rappelle GET /api/sso/callback?code&state :
# la Centrale échange le code contre l'identité (server→server, jamais dans l'URL),
# rattache STRICTEMENT à un compte existant (aucune auto-création), pose la session, 303 vers /sso/cmc.

SSO_PROTOCOL = "cmc-centrale.v1"
STATE_TTL_SECONDS = 600
CODE_EXCHANGE_PATH = "/api/sso/exchange"
CODE_START_PATH = "/api/sso/start"


def _sign_state(payload: dict) -> str:
    b64 = base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode().rstrip("=")
    sig = hmac.new(_secret().encode(), b64.encode(), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_state(state: str) -> dict:
    try:
        b64, sig = state.split(".", 1)
        expect = hmac.new(_secret().encode(), b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            raise ValueError("bad state signature")
        payload = json.loads(_b64d(b64))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="State SSO invalide")
    if abs(time.time() - float(payload.get("ts") or 0)) > STATE_TTL_SECONDS:
        raise HTTPException(status_code=400, detail="State SSO expiré — recommencez depuis la CMC")
    return payload


def _sso_error_redirect(msg: str) -> RedirectResponse:
    from urllib.parse import quote
    return RedirectResponse(url=f"/sso/cmc?error={quote(msg)}", status_code=303)


@cmc_router.get("/sso/start")
async def cmc_sso_start(next: str = "/dashboard"):
    """Démarre le SSO externe cmc-centrale.v1 : obtient un code de la CMC et redirige vers son autorisation."""
    # Protection open-redirect : la cible doit être un chemin interne.
    target = next if (next.startswith("/") and not next.startswith("//")) else "/dashboard"
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.post(f"{CMC_BASE}{CODE_START_PATH}",
                             json={"protocol": SSO_PROTOCOL, "redirect_uri": f"{CMC_BASE}{CODE_EXCHANGE_PATH}"},
                             headers={"Content-Type": "application/json",
                                      "X-Centrale-Signature": f"sha256={hmac.new(_secret().encode(), SSO_PROTOCOL.encode(), hashlib.sha256).hexdigest()}"})
        data = r.json() if r.status_code < 300 else {}
        authorize_url = data.get("authorize_url") or data.get("authorization_url")
    except Exception as exc:
        logger.warning("SSO start CMC indisponible: %s", exc)
        authorize_url = None
    state = _sign_state({"next": target, "ts": time.time(), "nonce": uuid.uuid4().hex[:12]})
    if authorize_url:
        sep = "&" if "?" in authorize_url else "?"
        return RedirectResponse(url=f"{authorize_url}{sep}state={state}", status_code=303)
    # La CMC n'a pas encore de broker de codes : repli explicite vers la page SSO CMC avec state signé.
    return RedirectResponse(url=f"{CMC_BASE}/sso/login?protocol={SSO_PROTOCOL}&state={state}", status_code=303)


@cmc_router.get("/sso/callback")
async def cmc_sso_callback(code: str = "", state: str = "", token: str = ""):
    """Retour de la CMC : échange le code à usage unique contre l'identité (server→server)."""
    # Compat ascendante : ancien format opaque ?token=<b64>.<sig> (sans state).
    if token and not code:
        return await _legacy_sso_login(token)
    payload = _verify_state(state)
    if not code:
        return _sso_error_redirect("Code SSO manquant")
    target = payload.get("next") if (payload.get("next") or "").startswith("/") else "/dashboard"
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.post(f"{CMC_BASE}{CODE_EXCHANGE_PATH}",
                             json={"protocol": SSO_PROTOCOL, "code": code},
                             headers={"Content-Type": "application/json",
                                      "X-Centrale-Signature": f"sha256={hmac.new(_secret().encode(), code.encode(), hashlib.sha256).hexdigest()}"})
        if r.status_code >= 300:
            logger.warning("SSO callback — échange code refusé par la CMC (%s)", r.status_code)
            return _sso_error_redirect("Code SSO invalide ou déjà utilisé")
        identity = r.json()
    except Exception as exc:
        logger.warning("SSO callback — CMC injoignable: %s", exc)
        return _sso_error_redirect("La CMC est injoignable — réessayez")
    email = str(identity.get("email") or "").strip().lower()
    if not email:
        return _sso_error_redirect("Identité CMC incomplète (email manquant)")
    return await _establish_sso_session(email, identity, target)


async def _establish_sso_session(email: str, identity: dict, target: str):
    """Rattache l'identité CMC à un compte Centrale EXISTANT (aucune auto-création), pose la session."""
    db = get_database()
    user = await db.users.find_one({"email": email})
    if not user:
        logger.warning("SSO CMC refusé — email inconnu: %s", email)
        return _sso_error_redirect("Aucun compte Centrale pour cet associé — contactez la coopérative")
    if user.get("suspended"):
        return _sso_error_redirect("Compte suspendu — contactez la coopérative")
    sync = {"cmc_synced_at": datetime.now(timezone.utc).isoformat(), "cmc_origin": True}
    if identity.get("tariff"):
        sync["cmc_tariff"] = str(identity["tariff"])[:60]
    if identity.get("company") and not user.get("company_name"):
        sync["company_name"] = str(identity["company"])[:120]
    await db.users.update_one({"id": user["id"]}, {"$set": sync})
    dest = target if target.startswith("/") else _space_for(user)
    resp = RedirectResponse(url=f"/sso/cmc?next={dest}", status_code=303)
    set_auth_cookie(resp, create_access_token({"sub": user["id"]}))
    logger.info("SSO CMC (v1): %s connecté → %s", email, dest)
    return resp


async def _legacy_sso_login(token: str):
    """Ancien format opaque /sso/login?token=... conservé pour compatibilité."""
    payload = _verify_sso_token(token)
    email = str(payload["email"]).strip().lower()
    return await _establish_sso_session(email, payload, "")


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
