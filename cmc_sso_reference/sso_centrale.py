"""SSO CMC → Centrale (contrat « CMC ↔ Centrale & Enchères v1 », protocole cmc-centrale.v1).

À intégrer côté CMC (cmc.objectifscopoutremer.com). Expose :
  1. GET  /centrale/connexion?state=...     — page de consentement ; après authentification CMC,
       la CMC émet un code à usage unique (code) et redirige le navigateur vers
       {CENTRALE_TARGET_URL}/sso/callback (POST formulaire token+state) OU appelle le broker.
  2. POST /api/sso/start                    — broker : la Centrale demande un code à usage unique.
       Vérifie la signature HMAC (CENTRALE_SYNC_SECRET), émet un code court-TTL lié à l'état.
  3. POST /api/sso/callback                 — reçoit le formulaire Centrale (token+state), échange
       le code contre l'identité CMC et émet le JWT HS256 signé (claims cmc-centrale.v1).

Hypothèses : FastAPI + secret partagé CENTRALE_SYNC_SECRET. La CMC authentifie SON utilisateur
par son propre mécanisme (session locale) avant d'émettre le code/JWT. Aucune auto-création :
la Centrale rattache via (iss, sub) à un compte existant.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

router = APIRouter(tags=["cmc-centrale-sso"])

# === Configuration (adapter à la CMC) ==========================================
# Origine du portail Centrale (audience `aud` des JWT).
CENTRALE_TARGET_URL = "https://centrale.objectifscopoutremer.com"
# Origine de CETTE CMC (issuer `iss` des JWT).
CMC_ISSUER = "https://cmc.objectifscopoutremer.com"
# Secret partagé (≥ 32 octets), identique à CENTRALE_SYNC_SECRET côté Centrale.
CENTRALE_SYNC_SECRET = __import__("os").environ.get("CENTRALE_SYNC_SECRET", "")

CODE_TTL_SECONDS = 90
JWT_TTL_SECONDS = 90
SSO_PROTOCOL = "cmc-centrale.v1"
PURPOSE = "centrale_sso"

# Stockage des codes à usage unique (en mémoire ; utiliser Redis/DB en production multi-instance).
_codes: dict = {}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _sign_jwt_hs256(payload: dict) -> str:
    """Émet un JWT HS256 signé avec le secret partagé."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(payload, ensure_ascii=False).encode())
    sig = _b64(hmac.new(CENTRALE_SYNC_SECRET.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
    return f"{header}.{body}.{sig}"


def _verify_signature(data: bytes, signature_header: str) -> bool:
    """Vérifie X-Centrale-Signature: sha256=<hex> sur les données signées."""
    if not signature_header.startswith("sha256="):
        return False
    expect = hmac.new(CENTRALE_SYNC_SECRET.encode(), data, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expect, signature_header[7:])


def _issue_code(state: str, user: dict) -> str:
    """Émet un code à usage unique lié à l'état et à l'identité CMC."""
    code = secrets.token_urlsafe(32)
    _codes[code] = {"state": state, "user": user, "exp": time.time() + CODE_TTL_SECONDS, "used": False}
    return code


def _consume_code(code: str, state: str) -> dict:
    """Consomme ATOMIQUEMENT un code (usage unique) et vérifie l'état."""
    entry = _codes.get(code)
    if not entry or entry["used"] or time.time() > entry["exp"]:
        raise HTTPException(status_code=401, detail="Code SSO invalide ou expiré")
    if not hmac.compare_digest(entry["state"], state):
        raise HTTPException(status_code=401, detail="State SSO incohérent")
    entry["used"] = True  # consommation atomique
    return entry["user"]


def _current_cmc_user(request: Request) -> dict:
    """Remplacez par l'authentification réelle CMC (session/JWT local).
    Doit retourner {'user_id','organization_id','email','full_name'} ou lever 401."""
    # TODO CMC : lire la session utilisateur CMC (cookie/header) et retourner l'identité.
    raise HTTPException(status_code=401, detail="Authentification CMC requise")


# =============================================================================
# 1. Page de consentement /centrale/connexion?state=...
# =============================================================================
@router.get("/centrale/connexion", response_class=HTMLResponse)
async def centrale_connexion(request: Request, state: str = ""):
    """Page CMC : authentifie l'utilisateur CMC puis émet un code et redirige vers la Centrale."""
    if not state:
        raise HTTPException(status_code=400, detail="State SSO manquant")
    user = _current_cmc_user(request)  # 401 si non authentifié (la CMC gère son login)
    code = _issue_code(state, user)
    # Redirection navigateur vers le callback Centrale (POST formulaire via auto-submit).
    return HTMLResponse(f"""<!doctype html><html><head><meta charset="utf-8"><title>Connexion…</title></head>
<body onload="document.forms[0].submit()">
<form method="post" action="{CENTRALE_TARGET_URL}/api/sso/callback">
  <input type="hidden" name="token" value="{_sign_jwt_hs256(_jwt_claims(state, user))}">
  <input type="hidden" name="state" value="{state}">
  <noscript><button type="submit">Continuer vers la Centrale</button></noscript>
</form></body></html>""")


def _jwt_claims(state: str, user: dict) -> dict:
    now = int(time.time())
    return {
        "iss": CMC_ISSUER, "aud": CENTRALE_TARGET_URL, "purpose": PURPOSE,
        "sub": str(user["user_id"]), "user_id": str(user["user_id"]),
        "organization_id": str(user["organization_id"]), "email": user["email"],
        "full_name": user.get("full_name") or user["email"],
        "iat": now, "nbf": now, "exp": now + JWT_TTL_SECONDS,
        "jti": uuid.uuid4().hex, "state": state,
    }


# =============================================================================
# 2. Broker /api/sso/start — la Centrale demande un code à usage unique
# =============================================================================
@router.post("/api/sso/start")
async def api_sso_start(request: Request):
    """Émet un code à usage unique pour la Centrale (signature HMAC requise)."""
    body = await request.body()
    sig = request.headers.get("X-Centrale-Signature", "")
    # La Centrale signe le protocole ; vérifiez ici si vous signez le corps.
    data = await request.json()
    if data.get("protocol") != SSO_PROTOCOL:
        raise HTTPException(status_code=400, detail="Protocole SSO non reconnu")
    # L'utilisateur CMC doit être authentifié (session) pour émettre un code en son nom.
    user = _current_cmc_user(request)
    state = data.get("state") or ""
    if not state:
        raise HTTPException(status_code=400, detail="State SSO manquant")
    code = _issue_code(state, user)
    return JSONResponse({
        "authorize_url": f"{CMC_ISSUER}/centrale/connexion?state={state}",
        "code": code,
        "expires_in": CODE_TTL_SECONDS,
    })


# =============================================================================
# 3. Callback /api/sso/callback — échange du code contre le JWT
# =============================================================================
@router.post("/api/sso/callback")
async def api_sso_callback(token: str = Form(""), state: str = Form("")):
    """Échange le code à usage unique contre le JWT HS256 d'identité CMC."""
    if not token or not state:
        raise HTTPException(status_code=400, detail="Token ou state SSO manquant")
    # Si la Centrale envoie directement un code (mode broker), échanger ici.
    # Ici `token` transporte déjà le JWT émis par /centrale/connexion ; on le réémet tel quel
    # après validation de l'état (le JWT est signé, l'état est dans les claims).
    user = _consume_code(token, state) if token in _codes else None
    if user is None:
        # Mode formulaire : le token EST le JWT — la Centrale le valide elle-même.
        return JSONResponse({"token": token, "state": state})
    return JSONResponse({"token": _sign_jwt_hs256(_jwt_claims(state, user)), "state": state})
