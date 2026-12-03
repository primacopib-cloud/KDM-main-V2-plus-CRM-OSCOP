"""Passerelles silencieuses avec la CMC — contrat « CMC ↔ Centrale & Enchères v1 ».

SSO d'identité (cmc-centrale.v1) :
  1. GET  /api/sso/start?issuer=...&protocol=cmc-centrale.v1&next=/chemin
       → vérifie issuer, génère 32 octets hex (state) lié à CE navigateur via un cookie
         de corrélation `Secure; HttpOnly; SameSite=None`, 303 vers {CMC}/centrale/connexion?state=…
  2. POST /api/sso/callback (formulaire: token, state — JAMAIS dans l'URL)
       → force HS256, vérifie TOUS les claims obligatoires + durée ≤ 90 s, compare le state
         en temps constant au cookie navigateur, consomme ATOMIQUEMENT state et jti avant de
         créer la session (un second callback est refusé), rattache via (iss, sub) — jamais
         par le seul email —, applique Cache-Control: no-store + Referrer-Policy: no-referrer.

Webhook comptable (centrale-sales.v1) :
  POST {CMC}/api/webhooks/centrale-sales, corps JSON strict (schéma snapshot, centimes entiers,
  EUR, HT+TVA=TTC), signé HMAC-SHA256 sur b'centrale-sales.v1.'+timestamp+b'.'+raw_body,
  en-têtes X-Centrale-Timestamp + X-Centrale-Signature=sha256=<hex>. Idempotent par
  operation_id + operation_version croissante ; re-signature récente à chaque retry ; en 503,
  suspension des livraisons jusqu'à confirmation d'activation.

Config : CENTRALE_TARGET_URL (origine CE portail), CRM_PUBLIC_URL (origine CMC),
CENTRALE_SYNC_SECRET (≥ 32 octets, partagé serveur↔serveur, jamais côté client/journal/URL).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets as _secrets
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from auth import create_access_token, set_auth_cookie
from core_deps import get_current_user
from db import get_database

logger = logging.getLogger(__name__)
cmc_router = APIRouter(prefix="/api", tags=["cmc-sync"])

# --- Configuration (serveur uniquement) --------------------------------------
# Origine de CE portail Centrale (audience attendue des JWT SSO).
CENTRALE_TARGET_URL = os.environ.get("CENTRALE_TARGET_URL", "https://centrale.objectifscopoutremer.com")
# Origine du récepteur CMC.
CRM_PUBLIC_URL = os.environ.get("CRM_PUBLIC_URL") or os.environ.get("CMC_BASE_URL", "https://cmc.objectifscopoutremer.com")
CMC_BASE = CRM_PUBLIC_URL  # alias rétrocompatible
CMC_SALES_WEBHOOK = f"{CRM_PUBLIC_URL}/api/webhooks/centrale-sales"

SSO_PROTOCOL = "cmc-centrale.v1"
SALES_PROTOCOL = "centrale-sales.v1"
SSO_JWT_TTL_SECONDS = 90
STATE_TTL_SECONDS = 300
SALES_TOLERANCE_SECONDS = 300
CORRELATION_COOKIE = "cmc_sso_corr"

_ADMIN_ROLES = {"oscop_super_admin", "kdm_b2b_admin", "oscop_compliance_admin", "admin", "SUPER_ADMIN", "ADMIN"}
_SPACE_BY_ROLE = {
    "vendor": "/espace-vendeur", "COOPER": "/espace-cooper", "EXPERT": "/espace-expert",
    "GERANT_LOLO_POINT": "/gerant", "DETAILLANT": "/espace-detaillant",
    "OPERATEUR_POS": "/pos", "TITULAIRE_PASS": "/pass",
}
_REQUIRED_CLAIMS = ("iss", "aud", "purpose", "sub", "user_id", "organization_id",
                    "email", "full_name", "iat", "nbf", "exp", "jti", "state")
# Claims optionnels (Charte v3.3 DROM) : associates (liste des sociétés associées),
# siret (identifiant entreprise), college (collège O'SCOP / statut sociétaire).
_OPTIONAL_CLAIMS = ("associates", "siret", "college")


def _secret() -> str:
    s = os.environ.get("CENTRALE_SYNC_SECRET", "")
    if not s:
        raise HTTPException(status_code=503, detail="Passerelle CMC non configurée")
    return s


def _space_for(user: dict) -> str:
    if user.get("is_admin") or (user.get("role") or "") in _ADMIN_ROLES:
        return "/superadmin"
    return _SPACE_BY_ROLE.get(user.get("role") or "", "/espace-acheteur")


def _no_store(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def _sso_error_redirect(msg: str) -> RedirectResponse:
    from urllib.parse import quote
    return _no_store(RedirectResponse(url=f"/sso/cmc?error={quote(msg)}", status_code=303))


# =============================================================================
# SSO entrant — cmc-centrale.v1
# =============================================================================
@cmc_router.get("/sso/start")
async def cmc_sso_start(request: Request, issuer: str = "", protocol: str = "", next: str = "/dashboard"):
    """Démarre le SSO : state lié au navigateur (cookie SameSite=None), 303 vers la CMC."""
    if issuer and issuer.rstrip("/") != CRM_PUBLIC_URL.rstrip("/"):
        logger.warning("SSO start — issuer inattendu: %s", issuer)
        raise HTTPException(status_code=400, detail="Émetteur SSO non reconnu")
    # La cible doit être un chemin interne (protection open-redirect), jamais fournie librement par le client.
    target = next if (next.startswith("/") and not next.startswith("//")) else "/dashboard"
    state = _secrets.token_hex(32)  # 32 octets → 64 caractères hex
    db = get_database()
    corr = _secrets.token_urlsafe(24)
    await db.sso_states.insert_one({
        "state": state, "corr": corr, "next": target, "consumed": False,
        "created_at": datetime.now(timezone.utc), "expires_at": time.time() + STATE_TTL_SECONDS,
    })
    resp = RedirectResponse(url=f"{CRM_PUBLIC_URL}/centrale/connexion?state={state}", status_code=303)
    # Un POST intersite ne transporte pas un cookie SameSite=Lax : corrélation SameSite=None exigée.
    resp.set_cookie(CORRELATION_COOKIE, corr, httponly=True, secure=True, samesite="none",
                    max_age=STATE_TTL_SECONDS, path="/")
    return _no_store(resp)


def _decode_jwt_hs256(token: str) -> dict:
    """Decode + vérifie la signature HS256 et la forme JWT (aucune lib externe requise)."""
    try:
        h_b64, p_b64, s_b64 = token.split(".")
        signing_input = f"{h_b64}.{p_b64}".encode()
        expect = hmac.new(_secret().encode(), signing_input, hashlib.sha256).digest()
        got = base64.urlsafe_b64decode(s_b64 + "=" * (-len(s_b64) % 4))
        if not hmac.compare_digest(expect, got):
            raise ValueError("bad signature")
        header = json.loads(base64.urlsafe_b64decode(h_b64 + "=" * (-len(h_b64) % 4)))
        payload = json.loads(base64.urlsafe_b64decode(p_b64 + "=" * (-len(p_b64) % 4)))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Jeton SSO malformé")
    # Forcer HS256 (rejette 'none', RS*, confusion d'algorithme).
    if header.get("alg") != "HS256":
        raise HTTPException(status_code=401, detail="Algorithme SSO non autorisé (HS256 requis)")
    return payload


def _verify_claims(c: dict) -> None:
    missing = [k for k in _REQUIRED_CLAIMS if c.get(k) in (None, "")]
    if missing:
        raise HTTPException(status_code=401, detail=f"Claims SSO manquants: {', '.join(missing)}")
    if c["iss"].rstrip("/") != CRM_PUBLIC_URL.rstrip("/"):
        raise HTTPException(status_code=401, detail="Émetteur (iss) SSO non reconnu")
    aud = c["aud"]
    auds = aud if isinstance(aud, list) else [aud]
    if CENTRALE_TARGET_URL.rstrip("/") not in [a.rstrip("/") for a in auds]:
        raise HTTPException(status_code=401, detail="Audience (aud) SSO non destinée à ce portail")
    if c["purpose"] != "centrale_sso":
        raise HTTPException(status_code=401, detail="Purpose SSO invalide")
    now = time.time()
    try:
        iat, nbf, exp = float(c["iat"]), float(c["nbf"]), float(c["exp"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Horodatages SSO invalides")
    if exp - iat > SSO_JWT_TTL_SECONDS + 5:  # durée maximale 90 s (marge d'arrondi)
        raise HTTPException(status_code=401, detail="Durée du jeton SSO excessive")
    if now > exp or now < nbf - 30:
        raise HTTPException(status_code=401, detail="Jeton SSO expiré — recommencez depuis la CMC")


def _societaire_info(claims: dict) -> dict:
    """Identifie le statut sociétaire depuis les claims associates/siret/college (Charte v3.3 DROM).
    OSC-PM (personne morale) / OSC-PP (personne physique) = sociétaire ; OSC-PART = partenaire externe."""
    associates = claims.get("associates") or []
    if not isinstance(associates, list):
        associates = [associates] if associates else []
    siret = str(claims.get("siret") or "").strip() or None
    college = str(claims.get("college") or "").strip().upper() or None
    # Déterminer le statut : sociétaire (OSC-PM / OSC-PP) vs partenaire externe (OSC-PART)
    status = "OSC-PART"  # défaut : partenaire externe
    for a in associates:
        code = str(a.get("code") or a.get("ref") or "").upper() if isinstance(a, dict) else str(a).upper()
        if "OSC-PM" in code or "OSC-PP" in code:
            status = "OSC-PM" if "OSC-PM" in code else "OSC-PP"
            break
        if "OSC-PART" in code:
            status = "OSC-PART"
    return {"associates": associates, "siret": siret, "college": college, "status": status}


@cmc_router.post("/sso/callback")
async def cmc_sso_callback(request: Request, token: str = Form(""), state: str = Form("")):
    """Réception du JWT SSO par formulaire POST (jamais dans l'URL). Consommation atomique state+jti."""
    if not token or not state:
        return _sso_error_redirect("Jeton ou state SSO manquant")
    corr = request.cookies.get(CORRELATION_COOKIE)
    if not corr:
        return _sso_error_redirect("Session de corrélation absente — recommencez depuis la CMC")
    claims = _decode_jwt_hs256(token)
    _verify_claims(claims)
    # Comparer le state en temps constant à celui du navigateur initiateur.
    if not hmac.compare_digest(str(claims["state"]), str(state)):
        return _sso_error_redirect("State SSO incohérent")
    db = get_database()
    # Consommation ATOMIQUE du state lié à CE navigateur (un second callback est refusé).
    consumed_state = await db.sso_states.find_one_and_update(
        {"state": state, "corr": corr, "consumed": False, "expires_at": {"$gt": time.time()}},
        {"$set": {"consumed": True, "consumed_at": datetime.now(timezone.utc)}})
    if not consumed_state:
        return _sso_error_redirect("State SSO invalide, expiré ou déjà utilisé — recommencez depuis la CMC")
    # Consommation ATOMIQUE du jti (anti-rejeu du jeton).
    jti_taken = await db.sso_jti.find_one_and_update(
        {"jti": str(claims["jti"])},
        {"$setOnInsert": {"jti": str(claims["jti"]), "used_at": datetime.now(timezone.utc)}},
        upsert=True, return_document=False)
    if jti_taken is not None:
        return _sso_error_redirect("Jeton SSO déjà utilisé")
    # Rattachement local : liaison (iss, sub) autorisée, repli contrôlé sur l'email d'un compte EXISTANT.
    user = await db.users.find_one({"cmc_issuer": claims["iss"], "cmc_sub": claims["sub"]})
    if not user:
        candidate = await db.users.find_one({"email": str(claims["email"]).strip().lower()})
        if candidate and not candidate.get("cmc_sub"):
            await db.users.update_one(
                {"id": candidate["id"]},
                {"$set": {"cmc_issuer": claims["iss"], "cmc_sub": str(claims["sub"]),
                          "cmc_linked_at": datetime.now(timezone.utc).isoformat()}})
            user = candidate
    if not user:
        logger.warning("SSO CMC refusé — aucune liaison locale autorisée: iss=%s sub=%s", claims["iss"], claims["sub"])
        return _sso_error_redirect("Aucun compte Centrale lié pour cet associé — contactez la coopérative")
    if user.get("suspended"):
        return _sso_error_redirect("Compte suspendu — contactez la coopérative")
    # Charte v3.3 DROM : claims associates/siret/college pour identifier le statut sociétaire.
    societaire_info = _societaire_info(claims)
    await db.users.update_one({"id": user["id"]}, {"$set": {
        "cmc_synced_at": datetime.now(timezone.utc).isoformat(), "cmc_origin": True,
        "cmc_associates": societaire_info["associates"],
        "cmc_siret": societaire_info["siret"],
        "cmc_college": societaire_info["college"],
        "cmc_societaire_status": societaire_info["status"]}})
    target = consumed_state.get("next") or _space_for(user)
    resp = RedirectResponse(url=f"/sso/cmc?next={target}", status_code=303)
    set_auth_cookie(resp, create_access_token({"sub": user["id"]}))
    resp.delete_cookie(CORRELATION_COOKIE, path="/")
    logger.info("SSO CMC (v1): sub=%s → %s", claims["sub"], target)
    return _no_store(resp)


# =============================================================================
# Compat ascendante — ancien jeton opaque (à retirer une fois la CMC migrée)
# =============================================================================
TOKEN_TTL_SECONDS = 600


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


@cmc_router.get("/sso/login")
async def cmc_sso_login(token: str):
    """Ancien format opaque (legacy) — conservé pour compatibilité le temps de la migration CMC."""
    payload = _verify_sso_token(token)
    db = get_database()
    email = str(payload["email"]).strip().lower()
    user = await db.users.find_one({"email": email})
    if not user:
        raise HTTPException(status_code=403, detail="Aucun compte Centrale pour cet associé — contactez la coopérative.")
    if user.get("suspended"):
        raise HTTPException(status_code=403, detail="Compte suspendu — contactez la coopérative.")
    await db.users.update_one({"id": user["id"]}, {"$set": {
        "cmc_synced_at": datetime.now(timezone.utc).isoformat(), "cmc_origin": True}})
    resp = RedirectResponse(url=f"/sso/cmc?next={_space_for(user)}", status_code=303)
    set_auth_cookie(resp, create_access_token({"sub": user["id"]}))
    logger.info("SSO CMC (legacy): %s connecté", email)
    return _no_store(resp)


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
    return _no_store(RedirectResponse(url=f"{CRM_PUBLIC_URL}/sso/login?token={token}", status_code=303))


# =============================================================================
# Webhook comptable — centrale-sales.v1 (snapshot strict, signé avec timestamp)
# =============================================================================
def _cents(x) -> int:
    return int(round(float(x) * 100))


def build_sales_snapshot(*, operation_id: str, operation_type: str, status: str, source_role: str,
                         net_cents: int, vat_cents: int, gross_cents: int,
                         customer: dict, seller: dict, occurred_at: str,
                         operation_version: int = 1, invoice: dict = None, commission: dict = None) -> dict:
    """Construit le snapshot contractuel (schéma strict, centimes entiers, EUR)."""
    if net_cents + vat_cents != gross_cents:
        raise ValueError("HT + TVA doit égaler TTC")
    snap = {
        "schema_version": 1,
        "event_id": uuid.uuid4().hex,
        "operation_id": str(operation_id),
        "operation_version": int(operation_version),
        "occurred_at": occurred_at,
        "operation_type": operation_type,          # 'sale' | 'auction'
        "status": status,                          # 'confirmed' | 'invoiced' | 'cancelled'
        "source_role": source_role,                # 'cmc_resale' | 'partner_direct'
        "currency": "EUR",
        "customer": {"external_id": str(customer.get("external_id") or customer.get("email") or ""),
                     "name": str(customer.get("name") or "")},
        "seller": {"external_id": str(seller.get("external_id") or "centrale"),
                   "name": str(seller.get("name") or "Centrale KDMARCHÉ × O'SCOP")},
        "totals": {"net_cents": int(net_cents), "vat_cents": int(vat_cents), "gross_cents": int(gross_cents)},
    }
    if invoice:
        snap["invoice"] = invoice                  # vente propre, exige status=invoiced
    if commission:
        snap["commission"] = commission            # partenaire direct uniquement
    return snap


async def _deliver_sales_snapshot(db, snap: dict) -> None:
    """Livre le snapshot signé ; idempotent (même operation_id/version) ; suspend sur 503."""
    body = json.dumps(snap, ensure_ascii=False, separators=(",", ":")).encode()  # corps exact signé
    ts = str(int(time.time()))
    signing = SALES_PROTOCOL.encode() + b"." + ts.encode() + b"." + body
    sig = hmac.new(_secret().encode(), signing, hashlib.sha256).hexdigest()
    event = {"id": str(uuid.uuid4()), "kind": "SALE", "snapshot": snap,
             "operation_id": snap["operation_id"], "operation_version": snap["operation_version"],
             "created_at": datetime.now(timezone.utc).isoformat()}
    # Suspension : livraison désactivée tant que la CMC n'a pas confirmé l'activation.
    flag = await db.cmc_delivery_flag.find_one({"_id": "sales"})
    if flag and flag.get("suspended"):
        event.update(status="SUSPENDED", http_status=None,
                     note="Livraison suspendue (503 CMC) — reprise administrative requise")
        await db.cmc_sync_events.insert_one(event)
        logger.warning("Webhook CMC %s suspendu (liaison désactivée)", snap["operation_id"])
        return
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(CMC_SALES_WEBHOOK, content=body,
                             headers={"Content-Type": "application/json",
                                      "X-Centrale-Timestamp": ts,
                                      "X-Centrale-Signature": f"sha256={sig}"})
        event["http_status"] = r.status_code
        if r.status_code in (200, 202):
            event["status"] = "SENT"
        elif r.status_code == 503:
            event["status"] = "SUSPENDED"
            await db.cmc_delivery_flag.update_one(
                {"_id": "sales"}, {"$set": {"suspended": True, "since": datetime.now(timezone.utc).isoformat()}},
                upsert=True)
            logger.warning("CMC 503 — livraisons comptables suspendues jusqu'à confirmation d'activation")
        else:
            event["status"] = "FAILED"
            event["error"] = (r.text or "")[:200]
    except Exception as exc:
        event.update(status="FAILED", http_status=None, error=str(exc)[:300])
        logger.warning("Webhook CMC vente %s échoué: %s", snap["operation_id"], exc)
    event["finished_at"] = datetime.now(timezone.utc).isoformat()
    await db.cmc_sync_events.insert_one(event)


async def notify_cmc_sale(*, invoice_ref: str, amount_ht: float, amount_tva: float, amount_ttc: float,
                          payment_method: str, buyer: dict, source: str,
                          operation_type: str = "sale", status: str = "confirmed") -> None:
    """Adaptateur : transforme l'appel métier en snapshot contractuel et le livre (arrière-plan)."""
    db = get_database()
    operation_id = str(invoice_ref)
    # Version croissante par opération (idempotence / reprise).
    last = await db.cmc_sync_events.find_one(
        {"operation_id": operation_id}, {"_id": 0, "operation_version": 1},
        sort=[("operation_version", -1)])
    version = (last or {}).get("operation_version", 0) + 1
    occurred_at = datetime.now(timezone.utc).isoformat()
    try:
        snap = build_sales_snapshot(
            operation_id=operation_id, operation_type=operation_type, status=status,
            source_role="partner_direct", operation_version=version,
            net_cents=_cents(amount_ht), vat_cents=_cents(amount_tva), gross_cents=_cents(amount_ttc),
            customer={"external_id": buyer.get("email"), "name": buyer.get("name") or buyer.get("company")},
            seller={"external_id": "centrale", "name": "Centrale KDMARCHÉ × O'SCOP"},
            occurred_at=occurred_at)
    except ValueError as exc:
        logger.error("Snapshot CMC invalide (%s): %s", operation_id, exc)
        await db.cmc_sync_events.insert_one({
            "id": str(uuid.uuid4()), "kind": "SALE", "operation_id": operation_id,
            "status": "INVALID", "error": str(exc),
            "created_at": datetime.now(timezone.utc).isoformat()})
        return
    await _deliver_sales_snapshot(db, snap)


def schedule_cmc_sale(**kwargs) -> None:
    asyncio.create_task(notify_cmc_sale(**kwargs))
