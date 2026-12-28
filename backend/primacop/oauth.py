"""Liaison PRIMACOP, un document Motor atomique par application, vendeur et environnement.

Référence Alibaba Buyer ISV https://openapi.alibaba.com/doc/doc.htm#/?docId=99
Le routeur authentifie et habilite l'administrateur avant start, confirm et disconnect.
Le retour utilise le cookie Secure HttpOnly SameSite=Lax émis au démarrage.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from cryptography.fernet import Fernet, InvalidToken

CALLBACK = "https://centrale.objectifscopoutremer.com/api/alibaba/callback"
AUTHORIZE = "https://openapi-auth.alibaba.com/oauth/authorize"
FLOW_TTL = 600
_FLOW_FIELDS = ("state_hash", "binding_hash", "flow_mode", "started_by", "flow_until")


class AlibabaError(Exception):
    """Les textes sont locaux. Ne jamais recopier une réponse fournisseur."""
    def __init__(self, code: str, message: str, uncertain: bool = False):
        self.code, self.message, self.uncertain = code, message, uncertain
        super().__init__(message)


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _now():
    return int(time.time())


def _unset(*keys):
    return dict.fromkeys(keys, "")


def _invalid_flow():
    return AlibabaError("state", "Retour Alibaba invalide, expiré ou déjà utilisé. Recommencez la liaison.")


def _reconnect():
    return AlibabaError("reconnect", "Reconnexion requise. Relancez l’autorisation du compte PRIMACOP.")


def _expiry(data, issued, seconds_key, absolute_key):
    ttl = str(data.get(seconds_key, 0))
    if not re.fullmatch(r"[0-9]{1,11}", ttl):
        raise _reconnect()
    end = issued + int(ttl)
    absolute = data.get(absolute_key)
    if absolute is not None:
        # L'exemple Buyer renvoie des dates Unix en millisecondes.
        if not re.fullmatch(r"[0-9]{1,14}", str(absolute)):
            raise _reconnect()
        epoch = int(absolute)
        end = min(end, epoch // 1000 if epoch >= 10**12 else epoch)
    return end


class BuyerOAuth:
    def __init__(self, db, cfg):
        self.db = db
        self.cfg = dict(cfg)
        self.scope = _digest("primacop", str(cfg.get("app_key")), cfg.get("vendor_id"),
                             cfg.get("redirect_uri"), cfg.get("environment", ""))
        self._profile = {"_id": self.scope}

    def _check(self):
        c = self.cfg
        if c.get("enabled") is not True or c.get("mode") not in ("lecture", "production"):
            raise AlibabaError("disabled", "L’accès externe Alibaba est désactivé dans ce mode.")
        redirect = c.get("redirect_uri")
        if redirect != CALLBACK:
            # Aucun hôte arbitraire ou fourni par le navigateur n'est accepté.
            try:
                uri = urlsplit(redirect or "")
                valid = (c["mode"] == "lecture" and redirect == c.get("preview_redirect_uri")
                         and uri.scheme == "https"
                         and uri.hostname and uri.hostname != "testapp.com"
                         and not uri.hostname.endswith(".testapp.com")
                         and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
                                          uri.hostname)
                         and redirect == f"https://{uri.hostname}/api/alibaba/callback")
            except (TypeError, ValueError):
                valid = False
            if not valid:
                raise AlibabaError("callback", "URL de retour Alibaba non autorisée.")
        if (str(c.get("app_key")) != "506472" or not c.get("vendor_id")
                or not isinstance(c.get("app_secret"), str) or not c["app_secret"].strip()):
            raise AlibabaError("config", "Identité PRIMACOP ou configuration Alibaba incomplète.")
        try:
            return Fernet(c.get("token_key") or b"")
        except (TypeError, ValueError):
            raise AlibabaError("config", "Clé de chiffrement Alibaba absente ou invalide.") from None

    async def _exchange(self, path, params):
        raise NotImplementedError

    async def status(self):
        result = dict(connected=False, pending=False, account="", account_ref="",
                      expires_at=None, reconnect_required=False, configured=False)
        try:
            self._check()
        except AlibabaError as exc:
            return {**result, "diagnostic": exc.message}
        result["configured"] = True
        doc = await self.db.primacop_oauth.find_one(self._profile)
        if not doc:
            return result
        now = _now()
        linked = bool(doc.get("sealed") and doc.get("confirmed"))
        pending = bool(doc.get("sealed") and not linked and doc.get("confirm_until", 0) > now
                       and doc["access_until"] > now)
        live = bool(linked and max(doc["access_until"], doc["refresh_until"]) > now)
        if pending or live:
            try:
                self._unseal(doc)
            except AlibabaError:
                live = pending = False
        result.update(
            connected=live, pending=pending, account=doc.get("label", ""),
            account_ref=doc.get("pinned", ""),
            reconnect_required=bool(doc.get("sealed") or doc.get("invalidated")) and not (live or pending),
        )
        if doc.get("access_until"):
            result["expires_at"] = datetime.fromtimestamp(doc["access_until"], timezone.utc).isoformat()
        return result

    async def start(self, actor: str):
        self._check()
        if not isinstance(actor, str) or not actor:
            raise _invalid_flow()
        state = secrets.token_urlsafe(32)
        binding = secrets.token_urlsafe(32)
        # Recommencer invalide tout ancien retour, même si l'échange est en cours.
        await self.db.primacop_oauth.update_one(self._profile, {
            "$set": {"state_hash": _digest(state), "binding_hash": _digest(binding),
                     "flow_mode": self.cfg["mode"], "started_by": _digest(actor),
                     "flow_until": _now() + FLOW_TTL},
            "$unset": _unset("exchange"),
        }, upsert=True)
        params = dict(response_type="code", client_id=str(self.cfg["app_key"]),
                      redirect_uri=self.cfg["redirect_uri"], state=state)
        # Le guide Buyer ne documente pas PKCE. Sans restitution du state, refus.
        return {"url": AUTHORIZE + "?" + urlencode(params), "binding": binding}

    def _credentials(self, data, issued, previous=None):
        cipher = self._check()
        buyer = str(data.get("buyer_id", ""))
        if (not re.fullmatch(r"[1-9][0-9]{0,31}", buyer)
                or data.get("account_platform", "buyApp") != "buyApp"):
            raise AlibabaError("account", "Impossible de vérifier l’identité du compte acheteur.")
        ref = _digest(self.scope, buyer)
        if previous and ref != previous.get("pinned"):
            raise AlibabaError("account", "Le compte acheteur a changé pendant le renouvellement.")
        access_until = _expiry(data, issued, "expires_in", "expire_time")
        refresh_until = _expiry(data, issued, "refresh_expires_in", "refresh_token_valid_time")
        if previous:
            refresh_until = min(refresh_until, previous["refresh_until"])
        access = data.get("access_token")
        refresh = data.get("refresh_token") if refresh_until > issued else None
        if (not isinstance(access, str) or not access or access_until <= _now()
                or (refresh_until > issued and (not isinstance(refresh, str) or not refresh))):
            raise _reconnect()
        generation = secrets.token_hex(16)
        payload = dict(access=access, refresh=refresh, scope=self.scope, ref=ref, generation=generation)
        return {
            "sealed": cipher.encrypt(json.dumps(payload).encode()).decode(),
            "generation": generation, "account_ref": ref,
            "label": "Acheteur ••••" + (buyer[-4:] if len(buyer) > 4 else buyer[-1:]),
            "access_until": access_until, "refresh_until": refresh_until,
            "refresh_at": access_until - min(1800, max(1, (access_until - issued) // 4)),
            "lease_until": 0, "retry_after": 0, "invalidated": False,
        }

    def _unseal(self, doc):
        try:
            body = json.loads(self._check().decrypt(doc["sealed"].encode()))
            if (body["scope"] != self.scope or body["ref"] != doc["account_ref"]
                    or body["generation"] != doc["generation"]
                    or (doc.get("confirmed") and body["ref"] != doc.get("pinned"))):
                raise _reconnect()
            return body
        except (InvalidToken, KeyError, TypeError, ValueError, AttributeError):
            raise _reconnect() from None

    async def callback(self, code: str, state: str, binding: str):
        if not all(isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9_-]{43}", s) for s in (state, binding)):
            raise _invalid_flow()
        self._check()
        exchange = secrets.token_hex(16)
        # find_one_and_update retourne le profil AVANT consommation, par défaut.
        doc = await self.db.primacop_oauth.find_one_and_update({
            **self._profile, "state_hash": _digest(state), "binding_hash": _digest(binding),
            "flow_mode": self.cfg["mode"], "flow_until": {"$gt": _now()},
        }, {"$unset": _unset(*_FLOW_FIELDS), "$set": {"exchange": exchange}})
        if not doc:
            raise _invalid_flow()
        if not isinstance(code, str) or not code.strip() or len(code) > 4096:
            raise AlibabaError("authorization", "Autorisation Alibaba refusée ou code absent.")
        if "admin_ids" in self.cfg:
            actor = next((uid for uid in self.cfg["admin_ids"] if _digest(uid) == doc["started_by"]), None)
            admin = await self.db.users.find_one({"id": actor}, {"is_active": 1, "role": 1}) if actor else None
            if (not admin or not admin.get("is_active", True)
                    or str(admin.get("role")).upper() not in ("SUPER_ADMIN", "OSCOP_SUPER_ADMIN")):
                raise _invalid_flow()
        issued = _now()
        data = await self._exchange("/auth/token/create", {"code": code})
        fresh = self._credentials(data, issued)
        pinned = doc.get("pinned")
        if (pinned or doc.get("account_ref")) and (pinned or doc["account_ref"]) != fresh["account_ref"]:
            raise AlibabaError("account", "Cet acheteur diffère du compte PRIMACOP. Liaison inchangée.")
        fresh.update(confirmed=bool(pinned), proposed_by=doc["started_by"], confirm_until=_now() + FLOW_TTL)
        result = await self.db.primacop_oauth.update_one(
            {**self._profile, "exchange": exchange},
            {"$set": fresh, "$unset": _unset("exchange", "lease")},
        )
        if not result.matched_count:
            raise _invalid_flow()
        return {"account": fresh["label"], "pending": not pinned}

    async def confirm(self, actor: str):
        self._check()
        now = _now()
        doc = await self.db.primacop_oauth.find_one({
            **self._profile, "confirmed": False, "confirm_until": {"$gt": now},
            "access_until": {"$gt": now}, "proposed_by": _digest(actor),
        })
        if not doc:
            raise _invalid_flow()
        identity = self._unseal(doc)["ref"]
        result = await self.db.primacop_oauth.update_one(
            {**self._profile, "confirmed": False, "generation": doc["generation"]},
            {"$set": {"confirmed": True, "pinned": identity},
             "$unset": _unset("confirm_until", "proposed_by")},
        )
        if not result.matched_count:
            raise _invalid_flow()
        return await self.status()

    async def disconnect(self, actor: str):
        # Conserver uniquement l'empreinte approuvée pour interdire la substitution.
        if self.cfg.get("mode") not in ("lecture", "production") or not actor:
            raise AlibabaError("disabled", "Aucune liaison réelle à supprimer dans ce mode.")
        await self.db.primacop_oauth.update_one(self._profile, {
            "$unset": _unset(*_FLOW_FIELDS, "exchange", "sealed", "generation", "account_ref", "label",
                             "confirm_until", "proposed_by", "access_until", "refresh_until",
                             "refresh_at", "lease", "lease_until", "retry_after", "confirmed", "invalidated"),
            "$set": {"disconnected_at": _now(), "disconnected_by": _digest(actor)},
        })
        return await self.status()

    async def _token(self):
        self._check()
        for _ in range(240):
            doc = await self.db.primacop_oauth.find_one(self._profile)
            if not doc or not doc.get("confirmed") or not doc.get("sealed"):
                raise _reconnect()
            now = _now()
            keys = self._unseal(doc)
            if doc["refresh_until"] <= now or now < doc["refresh_at"]:
                if doc["access_until"] <= now:
                    raise _reconnect()
                return keys["access"]
            if doc.get("retry_after", 0) > now:
                raise AlibabaError("unavailable", "Renouvellement refusé. Vérifiez les permissions et quotas.")
            lease = secrets.token_hex(16)
            guard = {**self._profile, "generation": doc["generation"], "confirmed": True}
            acquired = await self.db.primacop_oauth.update_one(
                {**guard, "lease_until": {"$lte": now}},
                {"$set": {"lease": lease, "lease_until": now + 60}},
            )
            if not acquired.matched_count:
                await asyncio.sleep(.1)
                continue
            # Un unique appel entre processus. Un retour tardif ne peut annuler une déconnexion.
            guard["lease"] = lease
            try:
                data = await self._exchange("/auth/token/refresh", {"refresh_token": keys["refresh"]})
                fresh = self._credentials(data, now, doc)
            except AlibabaError as exc:
                if exc.code in ("quota", "permission"):
                    await self.db.primacop_oauth.update_one(guard, {
                        "$set": {"retry_after": _now() + 60, "lease_until": 0},
                        "$unset": _unset("lease"),
                    })
                    raise
                await self.db.primacop_oauth.update_one(guard, {
                    "$unset": _unset("sealed", "generation", "lease"),
                    "$set": {"invalidated": True, "lease_until": 0},
                })
                raise _reconnect() from None
            changed = await self.db.primacop_oauth.update_one(
                guard, {"$set": fresh, "$unset": _unset("lease")})
            if not changed.matched_count:
                raise _reconnect()
            return data["access_token"]
        raise AlibabaError("unavailable", "Renouvellement Alibaba en cours. Réessayez plus tard.")

    async def refresh_if_due(self):
        """À appeler depuis la tâche périodique, sans journaliser son jeton."""
        if (await self.status())["connected"]:
            await self._token()
        return await self.status()
