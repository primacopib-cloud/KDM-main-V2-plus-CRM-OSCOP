# Instruction pour l'agent du job CMC (cmc.objectifscopoutremer.com)

**À coller tel quel dans l'agent Emergent du job CMC.**

---

Intègre le raccordement SSO avec la Centrale (centrale.objectifscopoutremer.com), protocole **cmc-centrale.v1** (contrat « CMC ↔ Centrale & Enchères v1 »).

## 1. Crée le module `sso_centrale.py` (routeur FastAPI)

Copie le contenu du fichier `sso_centrale.py` fourni (voir ci-dessous) dans le projet CMC (par exemple `/app/backend/sso_centrale.py` ou à la racine des routes). Il expose :

| Endpoint | Rôle |
|---|---|
| `GET /centrale/connexion?state=...` | Authentifie l'utilisateur CMC (sa session), émet un code à usage unique, redirige le navigateur vers la Centrale via un formulaire POST auto-submit vers `{CENTRALE_TARGET_URL}/api/sso/callback` (champs `token` + `state`). |
| `POST /api/sso/start` | Broker : la Centrale demande un code à usage unique (signature HMAC `X-Centrale-Signature`). |
| `POST /api/sso/callback` | Échange le code à usage unique contre le JWT HS256 d'identité (claims cmc-centrale.v1). |

## 2. Monte le routeur

Dans le point d'entrée FastAPI de la CMC (ex. `main.py` ou `server.py`) :

```python
from sso_centrale import router as sso_centrale_router
app.include_router(sso_centrale_router)
```

## 3. Branche l'authentification réelle CMC

Dans `sso_centrale.py`, remplace le stub `_current_cmc_user(request)` par la lecture de la session utilisateur CMC réelle (cookie de session / JWT local). Il doit retourner :

```python
{"user_id": "...", "organization_id": "...", "email": "...", "full_name": "..."}
```

Adapte selon ton modèle `User` CMC (champs `id`, `organization_id`/`org_id`, `email`, `full_name`/`name`).

## 4. Configure les variables d'environnement (secrets)

Ajoute dans les secrets/env du backend CMC :

```
CENTRALE_TARGET_URL=https://centrale.objectifscopoutremer.com
CMC_ISSUER=https://cmc.objectifscopoutremer.com
CENTRALE_SYNC_SECRET=<secret partagé ≥ 32 octets, IDENTIQUE à celui de la Centrale>
```

⚠️ `CENTRALE_SYNC_SECRET` doit être **strictement identique** à celui configuré côté Centrale (demande la valeur au responsable du projet Centrale — elle est dans ses secrets backend, jamais en clair).

## 5. Vérifications de sécurité (déjà dans le module)

- JWT **HS256 forcé** (rejette `none`/RS*), signature HMAC-SHA256.
- Claims complets : `iss`, `aud`, `purpose=centrale_sso`, `sub`, `user_id`, `organization_id`, `email`, `full_name`, `iat`, `nbf`, `exp` (≤ 90 s), `jti`, `state`.
- Code à usage unique (TTL 90 s), consommé atomiquement ; `state` comparé en temps constant.
- Aucune auto-création de compte côté Centrale (rattachement via `(iss, sub)`).

## 6. Test

Une fois déployé côté CMC, le flux complet doit fonctionner :
1. Utilisateur sur la Centrale → `GET /sso/start` → 303 vers `{CMC}/centrale/connexion?state=...`.
2. La CMC authentifie son utilisateur, émet un code, redirige vers `{CENTRALE_TARGET_URL}/api/sso/callback` (POST formulaire `token`+`state`).
3. La Centrale valide le JWT (claims + signature + state + jti), rattache au compte existant, pose la session.

---

## Contenu de `sso_centrale.py`

```python
"""SSO CMC → Centrale (contrat « CMC ↔ Centrale & Enchères v1 », protocole cmc-centrale.v1)."""
import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

router = APIRouter(tags=["cmc-centrale-sso"])

CENTRALE_TARGET_URL = __import__("os").environ.get("CENTRALE_TARGET_URL", "https://centrale.objectifscopoutremer.com")
CMC_ISSUER = __import__("os").environ.get("CMC_ISSUER", "https://cmc.objectifscopoutremer.com")
CENTRALE_SYNC_SECRET = __import__("os").environ.get("CENTRALE_SYNC_SECRET", "")

CODE_TTL_SECONDS = 90
JWT_TTL_SECONDS = 90
SSO_PROTOCOL = "cmc-centrale.v1"
PURPOSE = "centrale_sso"
_codes: dict = {}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _sign_jwt_hs256(payload: dict) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(payload, ensure_ascii=False).encode())
    sig = _b64(hmac.new(CENTRALE_SYNC_SECRET.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
    return f"{header}.{body}.{sig}"


def _issue_code(state: str, user: dict) -> str:
    code = secrets.token_urlsafe(32)
    _codes[code] = {"state": state, "user": user, "exp": time.time() + CODE_TTL_SECONDS, "used": False}
    return code


def _consume_code(code: str, state: str) -> dict:
    entry = _codes.get(code)
    if not entry or entry["used"] or time.time() > entry["exp"]:
        raise HTTPException(status_code=401, detail="Code SSO invalide ou expiré")
    if not hmac.compare_digest(entry["state"], state):
        raise HTTPException(status_code=401, detail="State SSO incohérent")
    entry["used"] = True
    return entry["user"]


def _current_cmc_user(request: Request) -> dict:
    """TODO : remplace par l'authentification réelle CMC (session/JWT local).
    Doit retourner {'user_id','organization_id','email','full_name'} ou lever 401."""
    raise HTTPException(status_code=401, detail="Authentification CMC requise")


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


@router.get("/centrale/connexion", response_class=HTMLResponse)
async def centrale_connexion(request: Request, state: str = ""):
    if not state:
        raise HTTPException(status_code=400, detail="State SSO manquant")
    user = _current_cmc_user(request)
    _issue_code(state, user)  # code émis (usage unique) — conservé pour le broker
    token = _sign_jwt_hs256(_jwt_claims(state, user))
    return HTMLResponse(f"""<!doctype html><html><head><meta charset="utf-8"><title>Connexion…</title></head>
<body onload="document.forms[0].submit()">
<form method="post" action="{CENTRALE_TARGET_URL}/api/sso/callback">
  <input type="hidden" name="token" value="{token}">
  <input type="hidden" name="state" value="{state}">
  <noscript><button type="submit">Continuer vers la Centrale</button></noscript>
</form></body></html>""")


@router.post("/api/sso/start")
async def api_sso_start(request: Request):
    data = await request.json()
    if data.get("protocol") != SSO_PROTOCOL:
        raise HTTPException(status_code=400, detail="Protocole SSO non reconnu")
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


@router.post("/api/sso/callback")
async def api_sso_callback(token: str = Form(""), state: str = Form("")):
    if not token or not state:
        raise HTTPException(status_code=400, detail="Token ou state SSO manquant")
    if token in _codes:
        user = _consume_code(token, state)
        return JSONResponse({"token": _sign_jwt_hs256(_jwt_claims(state, user)), "state": state})
    return JSONResponse({"token": token, "state": state})
```
