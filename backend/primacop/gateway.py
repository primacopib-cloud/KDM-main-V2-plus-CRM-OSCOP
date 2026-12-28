"""Client PRIMACOP pour Alibaba.com Open Platform, sans opération de paiement.

Signature et transport (guides de l'opérateur)
https://openapi.alibaba.com/doc/doc.htm#/?docId=60
https://openapi.alibaba.com/doc/doc.htm#/?docId=61
Les droits applicatifs ne sont pas déduits des groupes affichés dans la console.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import time
from urllib.parse import urlencode

import httpx

from .oauth import AlibabaError, BuyerOAuth

BASE = "https://openapi-api.alibaba.com/rest"
CHECK = "/eco/buyer/product/check"
SEARCH = "/eco/buyer/product/search"
DESCRIPTION = "/eco/buyer/product/description"
INVENTORY = "/eco/buyer/product/inventory"
FREIGHT = "/shipping/freight/calculate"
QUOTE = "/order/freight/calculate"
CREATE = "/buynow/order/create"
TRACK = "/order/logistics/tracking/get"
_TOKEN_PATHS = {"/auth/token/create", "/auth/token/refresh"}
_ALLOWED = {
    CHECK: {"query_req"}, SEARCH: {"param0"}, DESCRIPTION: {"query_req"}, INVENTORY: {"inv_req"},
    FREIGHT: {"destination_country", "product_id", "quantity", "zip_code", "dispatch_location"},
    QUOTE: {"e_company_id", "address", "destination_country", "logistics_product_list", "dispatch_location"},
    CREATE: {"channel_refer_id", "logistics_detail", "product_list"},
    TRACK: {"trade_id"},
}
_REQUIRED = {
    FREIGHT: {"destination_country", "product_id", "quantity"},
    QUOTE: {"e_company_id", "destination_country", "logistics_product_list"},
}
_MAX_BYTES = 4 * 1024 * 1024


def _sign(path, parameters, secret):
    data = path + "".join(k + parameters[k] for k in sorted(parameters) if parameters[k] and k != "sign")
    return hmac.new(secret.encode(), data.encode(), hashlib.sha256).hexdigest().upper()


def _encode(value):
    if isinstance(value, (dict, list, bool)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if isinstance(value, (str, int)):
        return str(value)
    raise ValueError()


def _blocked():
    return AlibabaError("forbidden", "Opération ou paramètres Alibaba non autorisés.")


def _uncertain():
    return AlibabaError("uncertain", "Résultat incertain. Vérifiez la commande chez Alibaba avant toute reprise.", True)


def _validate_create(params):
    # Aucun champ libre de paiement. La correspondance avec le lot approuvé relève
    # de la procédure de transmission qui appelle ce client.
    details, lines = params["logistics_detail"], params["product_list"]
    if (not isinstance(details, dict)
            or set(details) - {"carrier_code", "shipment_address", "dispatch_location"}
            or not details.get("carrier_code") or not params["channel_refer_id"]):
        raise _blocked()
    address = details.get("shipment_address")
    if (not isinstance(address, dict)
            or not all(address.get(k) for k in ("contact_person", "country", "country_code", "address"))
            or set(address) - {"address", "alternate_address", "city", "city_code", "contact_person",
                               "country", "country_code", "province", "province_code", "telephone", "zip"}):
        raise _blocked()
    if not isinstance(lines, list) or not lines:
        raise _blocked()
    for line in lines:
        if (not isinstance(line, dict) or set(line) != {"product_id", "quantity", "sku_id"}
                or not all(re.fullmatch(r"[1-9][0-9]{0,31}", str(v)) for v in line.values())):
            raise _blocked()


def _check_envelope(path, status, data):
    """Sépare l'état HTTP, le résultat de passerelle et le code métier Buyer."""
    malformed = AlibabaError("response", "Réponse Alibaba incomplète. Aucun résultat vérifié.")
    if not isinstance(data, dict):
        data = {}
    code = str(data.get("code", ""))
    nested = data.get("result")
    if not isinstance(nested, dict):
        nested = {}
    business = nested.get("code") if path == SEARCH else nested.get("result_code")
    expected = path in (CHECK, DESCRIPTION, INVENTORY, SEARCH)
    # Les messages distants servent au classement uniquement, jamais à l'affichage.
    hint = " ".join(str(item) for item in (
        code, data.get("message"), data.get("msg"), data.get("sub_code"), data.get("sub_msg"),
        business, nested.get("result_msg"), nested.get("message"),
    )).lower()
    if status == 429 or str(business) == "429" or any(
        x in hint for x in ("quota", "throttl", "ratelimit", "rate limit", "calllimit", "frequencylimit")
    ):
        raise AlibabaError("quota", "Quota Alibaba atteint. Attendez la prochaine fenêtre de consultation.")
    if status == 401 or any(x in hint for x in ("invalidaccesstoken", "incompleteaccess", "tokenexpired",
                                               "access token expired", "invalid access token")):
        raise AlibabaError("reconnect", "Autorisation Alibaba invalide. Reconnectez le compte PRIMACOP.")
    if status == 403 or code == "403" or str(business) == "403" or any(
        x in hint for x in ("permission", "accessdenied", "access denied", "forbidden", "unauthorized",
                            "insufficientisvpermissions", "not authorized", "isv.authorize")
    ):
        raise AlibabaError("permission", "Accès refusé par Alibaba. Vérifiez le groupe de permissions de cette opération.")
    if status < 200 or status >= 300 or code != "0":
        if path in _TOKEN_PATHS:
            raise AlibabaError("authorization", "Échange OAuth refusé par Alibaba. Relancez l’autorisation.")
        if path == CREATE and (not code or code == "0" or status >= 500 or status == 408):
            raise _uncertain()
        if not code and 200 <= status < 300:
            raise malformed
        if "signature" in hint:
            raise AlibabaError("signature", "Signature refusée. Vérifiez l’application et l’horloge du serveur.")
        if path in (FREIGHT, QUOTE) and any(x in hint for x in ("country", "route", "destination", "shipping")):
            raise AlibabaError("destination", "Aucune livraison confirmée pour cette destination et cette variante.")
        raise AlibabaError("business", "Appel rejeté par Alibaba. Vérifiez les paramètres et les droits de l’application.")
    if expected and business is None:
        raise malformed
    if business is not None and str(business) != "200":
        raise AlibabaError("business", "Alibaba a refusé la demande. Contrôlez les références, la destination et la quantité.")
    if path == CREATE:
        value = data.get("value")
        if not isinstance(value, dict) or not re.fullmatch(r"[1-9][0-9]*", str(value.get("trade_id", ""))):
            raise _uncertain()
    if path in (FREIGHT, QUOTE) and not isinstance(data.get("value"), list):
        raise malformed
    if path == TRACK and not isinstance(data.get("tracking_list"), list):
        raise malformed
    if path == SEARCH and (not isinstance(nested.get("data"), dict)
                           or not isinstance(nested["data"].get("products"), list)):
        raise malformed
    if path in (CHECK, INVENTORY) and not isinstance(nested.get("result_data"), list):
        raise malformed
    if path == DESCRIPTION and not isinstance(nested.get("result_data"), dict):
        raise malformed
    return data


async def _transport(request):
    # Utiliser directement le transport public HTTPX évite le journal automatique
    # des URL signées du client. Hôte fixe TLS, sans proxy système ni redirection.
    async with httpx.AsyncHTTPTransport(trust_env=False, retries=0) as transport:
        response = await transport.handle_async_request(request)
        try:
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > _MAX_BYTES:
                    raise ValueError()
                raw.extend(chunk)
            return response.status_code, raw
        finally:
            await response.aclose()


class Gateway(BuyerOAuth):
    async def _exchange(self, path, params):
        if path not in _TOKEN_PATHS:
            raise _blocked()
        return await self._request(path, params, "POST", None)

    async def call(self, path: str, params: dict, method="GET") -> dict:
        """Opération autorisée, réponse JSON brute contrôlée, usage serveur uniquement."""
        self._check()
        if (not isinstance(path, str) or path not in _ALLOWED or method not in ("GET", "POST")
                or not isinstance(params, dict) or set(params) - _ALLOWED[path]
                or not _REQUIRED.get(path, _ALLOWED[path]).issubset(params)):
            raise _blocked()
        generation = None
        if path == CREATE:
            if (self.cfg["mode"] != "production" or method != "POST"
                    or any(self.cfg.get(k) is not True
                           for k in ("order_create", "order_verified", "transfers", "publish"))):
                raise _blocked()
            _validate_create(params)
            gate = await self.db.primacop_controls.find_one({"_id": "production"}) or {}
            if gate.get("paused"):
                raise AlibabaError("paused", "Envoi suspendu par l’administrateur.")
            generation = gate.get("generation", 0)
        token = await self._token()
        return await self._request(path, params, method, token, generation)

    async def _request(self, path, params, method, token, generation=None):
        if path not in _ALLOWED and path not in _TOKEN_PATHS:
            raise _blocked()
        try:
            fields = {k: _encode(v) for k, v in params.items() if v is not None}
        except (TypeError, ValueError, RecursionError):
            raise _blocked() from None
        attempts = 1 if path in _TOKEN_PATHS or path == CREATE else 3
        for attempt in range(attempts):
            self._check()
            if token:
                # Empêche de relancer une lecture après déconnexion ou rotation.
                doc = await self.db.primacop_oauth.find_one({**self._profile, "confirmed": True})
                if not doc or self._unseal(doc)["access"] != token:
                    raise AlibabaError("reconnect", "Liaison Alibaba modifiée. Vérifiez son état.")
            if path == CREATE:
                halt = await self.db.primacop_controls.find_one({"_id": "production"}) or {}
                if halt.get("paused") or halt.get("generation", 0) != generation:
                    raise AlibabaError("paused", "Envoi suspendu par l’administrateur.")
            fields.update(app_key=str(self.cfg["app_key"]), timestamp=str(int(time.time() * 1000)),
                          simplify="true", sign_method="sha256")
            if token:
                fields["access_token"] = token
            fields["sign"] = _sign(path, fields, self.cfg["app_secret"])
            url = BASE + path
            # Le guide HTTP autorise POST pour toute opération et le demande
            # au-delà de 1 024 caractères. Ne pas mettre d'adresse en URL.
            post = method == "POST" or path in (CREATE, QUOTE) or len(url) + 1 + len(urlencode(fields)) >= 1024
            request = httpx.Request("POST" if post else "GET", url, headers={"Accept": "application/json"},
                                    extensions={"timeout": httpx.Timeout(12, connect=5).as_dict()},
                                    **({"data": fields} if post else {"params": fields}))
            try:
                status, raw = await asyncio.wait_for(_transport(request), timeout=20)
            except (asyncio.TimeoutError, httpx.HTTPError, OSError, ValueError):
                status, raw = 0, b""
            if status in (0, 408, 500, 502, 503, 504):
                if path == CREATE:
                    raise _uncertain()
                if attempt + 1 < attempts:
                    await asyncio.sleep(.25 * 2 ** attempt)
                    continue
                raise AlibabaError("unavailable", "Alibaba ne répond pas. Réessayez plus tard.")
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError):
                data = None
            try:
                return _check_envelope(path, status, data)
            except AlibabaError as exc:
                if token and exc.code == "reconnect":
                    # Invalider uniquement la paire effectivement refusée, jamais
                    # une nouvelle liaison ou un renouvellement intervenu depuis.
                    await self.db.primacop_oauth.update_one(
                        {**self._profile, "generation": doc["generation"]},
                        {"$unset": {"sealed": "", "generation": "", "lease": ""},
                         "$set": {"invalidated": True, "lease_until": 0}},
                    )
                raise
