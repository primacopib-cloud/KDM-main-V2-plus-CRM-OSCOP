"""Lots PRIMACOP. Une variante et une destination par commande pilote.

L'identifiant MongoDB unique réserve la totalité de la commande, y compris si
son contenu ou sa liaison change. Aucune reprise d'envoi automatique.
"""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
import re

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from .oauth import AlibabaError
from .orders_payment import eligible, hold_payment, now, record_payment, require, verify_payment

__all__ = ["Orders", "record_payment"]
PARTNER = "PARTNER_DIRECT_SALE"
SENT = ("sent", "partial", "delivered")
ERROR = "Résultat incertain. Vérifier la référence dans Alibaba avant toute autre démarche."


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _date(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt
    except (ValueError, TypeError, AttributeError):
        pass
    raise HTTPException(409, "Date de validité manquante ou incorrecte.")


def _entry(actor, status, message):
    return {"at": now(), "actor": str(actor)[:96], "status": status, "message": message}


def _view(lot):
    """Vue administrateur. Le détail de l'adresse reste dans la commande d'origine."""
    filtered = {k: v for k, v in lot.items() if k not in {"_id", "digest", "intent_id"}}
    # Les réponses fournisseur et informations de transport ne sont pas un
    # contrat d'affichage. Ne jamais reverser un devis brut dans l'interface.
    filtered["quote"] = {k: v for k, v in lot.get("quote", {}).items() if k in {
        "quantity", "unit_price_cents", "total_cents", "currency", "total_eur_cents",
        "margin_cents", "expires_at", "delay", "incoterm", "carrier", "delay_days",
        "min_days", "max_days", "version", "eta", "delivery_days", "freight_cents", "days",
    } and isinstance(v, (str, int, float))}
    if lot.get("quote", {}).get("freight") is not None:
        filtered["quote"]["freight_cents"] = int(Decimal(str(lot["quote"]["freight"])) * 100)
    return filtered


def _safe_parcels(previous, updates):
    require(isinstance(updates, list) and len(updates) <= 100, "Colis non vérifiables.")
    by_id = {(p["carrier"], p["tracking_number"]): p for p in previous}
    for incoming in updates:
        require(isinstance(incoming, dict), "Colis non reconnu.")
        number = incoming.get("tracking_number")
        carrier = incoming.get("carrier")
        state = incoming.get("status")
        require(isinstance(number, str) and re.fullmatch(r"[a-zA-Z0-9._ /-]{1,120}", number)
                and isinstance(carrier, str) and re.fullmatch(r"[\w.,&'’ ()/+\-]{1,100}", carrier)
                and state in ("shipped", "delivered", "returned", "delayed", "in_transit", "pending"),
                "Informations de suivi incomplètes.")
        old = by_id.get((carrier, number), {}).get("status")
        if old == "returned" or (old == "delivered" and state != "returned"):
            continue
        by_id[(carrier, number)] = {"tracking_number": number, "carrier": carrier, "status": state}
    require(len(by_id) <= 100, "Nombre de colis incohérent.")
    return list(by_id.values())


def _check_quote(quote, quantity):
    require(isinstance(quote, dict) and quote.get("quantity") == quantity
            and all(type(quote.get(k)) is int and quote[k] > 0
                    for k in ("unit_price_cents", "total_cents", "total_eur_cents"))
            and type(quote.get("margin_cents")) is int and quote["margin_cents"] >= 0
            and isinstance(quote.get("currency"), str) and re.fullmatch("[A-Z]{3}", quote["currency"]),
            "Quantités, montant, marge ou devise du devis à vérifier.")
    require(_date(quote.get("expires_at")) > datetime.now(timezone.utc), "Le devis est expiré.")


async def _snapshot(db, vendor, order_id):
    order = await db.orders.find_one({"id": order_id})
    require(order, "Commande client introuvable.", 404)
    require(not order.get("primacop_incident"), "Incident en cours. Contrôle KDMARCHÉ requis.")
    snap = order.get("primacop")
    items = order.get("items")
    require(isinstance(snap, dict) and isinstance(items, list) and len(items) == 1
            and isinstance(items[0], dict), "Le pilote exige une commande PRIMACOP séparée.")
    item = items[0]
    require(all(isinstance(snap.get(k), str) and snap[k].strip() for k in (
        "account_id", "supplier_id", "alibaba_product_id", "variant_id", "product_id",
        "sku", "destination", "draft_id",
    )) and snap.get("vendor_id") == vendor and snap.get("delivery_mode") in ("direct", "groupage")
        and isinstance(snap.get("address"), dict) and snap["address"],
        "Vendeur, variante ou destination non vérifiés.")
    quantity = snap.get("quantity")
    require(type(quantity) is int and quantity > 0 and item.get("quantity") == quantity
            and item.get("product_id") == snap["product_id"] and item.get("vendor_id") == vendor
            and item.get("sku", item.get("product_sku")) == snap["sku"]
            and item.get("sale_model") == PARTNER, "Ligne hors du circuit KDMARCHÉ.")
    roles = (order.get("roles_snapshot") or {}).get("items")
    if roles is not None:
        require(len(roles) == 1 and roles[0].get("sale_model") == PARTNER
                and roles[0].get("product_id") == snap["product_id"], "Circuit commercial incompatible.")
    product = await db.products.find_one({
        "id": snap["product_id"], "sku": snap["sku"], "vendor_id": vendor,
        "sale_model": PARTNER, "alibaba_draft_id": snap["draft_id"], "status": "ACTIVE",
    })
    require(product, "Offre suspendue, non rattachée ou autre vendeur.")
    match = await db.primacop_products.find_one({
        "_id": snap["draft_id"], "vendor_id": vendor, "account_id": snap["account_id"],
        "supplier_id": snap["supplier_id"], "product_id": snap["alibaba_product_id"],
        "sku_id": snap["variant_id"], "status": "published",
    }, {"_id": 1})
    require(match, "Correspondance du compte, du fournisseur ou de la variante non vérifiée.")
    quote = snap.get("quote")
    _check_quote(quote, quantity)
    require(quote.get("total_ttc_cents") == order.get("total_ttc_cents")
            and quote.get("subtotal_ht_cents") == quote["unit_price_cents"] * quantity
            and quote["subtotal_ht_cents"] - quote["total_eur_cents"] == quote["margin_cents"]
            and type(quote.get("tax_cents")) is int and quote["tax_cents"] >= 0
            and quote["subtotal_ht_cents"] + quote["tax_cents"] == order["total_ttc_cents"]
            and quote.get("delivery_mode") == snap["delivery_mode"]
            and quote.get("validated") is True
            and not order.get("return_discount_cents"),
            "Total ou mode de livraison différent de l’offre validée.")
    if "price_ht_cents" in item:
        require(item["price_ht_cents"] == quote["unit_price_cents"], "Prix de la ligne modifié.")
    return order, snap, quote


class Orders:
    def __init__(self, db, cfg, service):
        self.db = db
        self.cfg = cfg
        self.service = service
        self.simulation = cfg.get("mode") == "simulation"
        self.lots = db.alibaba_sim_lots if self.simulation else db.alibaba_lots

    def _active(self, sending=False):
        mode = self.cfg.get("mode")
        require(self.cfg.get("enabled") is True and mode in ("simulation", "lecture", "production"),
                "Connecteur suspendu.", 403)
        if sending:
            require(mode == "production" and not self.simulation and
                    all(self.cfg.get(k) is True for k in ("order_create", "publish", "order_verified", "transfers")),
                    "Transmission des achats désactivée.", 403)
        if not self.simulation:
            require(self.cfg.get("vendor_id"), "Vendeur PRIMACOP absent de la configuration.", 403)

    async def _generation(self):
        state = await self.db.primacop_controls.find_one({"_id": "production"}) or {}
        require(not state.get("paused"), "Nouveaux achats suspendus.")
        return state.get("generation", 0)

    def _scope(self):
        if self.simulation:
            return {"mode": "simulation"}
        return {"mode": "production", "vendor_id": self.cfg["vendor_id"]}

    async def _get(self, ref):
        lot = await self.lots.find_one({"_id": ref, **self._scope()})
        require(lot, "Lot introuvable pour ce vendeur.", 404)
        return lot

    async def _transition(self, lot, actor, state, message, *, extra=None, guard=None):
        """Une transition atomique seulement depuis l'état lu, même en cas de double clic."""
        query = {"_id": lot["id"], "status": lot["status"], **self._scope(), **(guard or {})}
        changes = {"status": state, "updated_at": now(), **(extra or {})}
        updated = await self.lots.find_one_and_update(
            query, {"$set": changes,
                    "$push": {"history": {"$each": [_entry(actor, state, message)], "$slice": -100}}},
            return_document=True)
        require(updated, "Lot déjà traité ou modifié. Actualisez la liste.")
        return updated

    async def list_orders(self):
        self._active()
        rows = await self.lots.find(self._scope()).sort("updated_at", -1).limit(200).to_list(200)
        return [_view(row) for row in rows]

    async def prepare(self, order_id: str, actor: str):
        self._active()
        require(self.cfg["mode"] == "production", "Utilisez la simulation dédiée.", 403)
        require(isinstance(order_id, str) and 0 < len(order_id) <= 128, "Référence invalide.", 422)
        vendor = self.cfg["vendor_id"]
        generation = await self._generation()
        order, snap, quote = await _snapshot(self.db, vendor, order_id)
        intent = await verify_payment(self.db, order)
        ref = "PAC-" + _digest(order_id)[:28]
        stamp = now()
        line = {k: snap[k] for k in ("product_id", "sku", "alibaba_product_id", "variant_id", "quantity")}
        line["line_id"] = order["items"][0].get("id") or ref + "-1"
        lot = {
            "_id": ref, "id": ref, "reference": ref, **self._scope(),
            "order_id": order_id, "order_number": order["order_number"], "intent_id": intent,
            **{k: snap[k] for k in ("account_id", "supplier_id", "destination", "delivery_mode", "draft_id")},
            "recipient": "Client" if snap["delivery_mode"] == "direct" else "Entrepôt",
            "items": [line], "quote": quote,
            **{k: quote[k] for k in ("total_cents", "currency", "total_eur_cents", "margin_cents")},
            "digest": _digest(snap), "generation": generation, "status": "draft", "payment_status": "paid",
            "supplier_payment_status": "not_paid", "alibaba_order_id": None, "parcels": [],
            "created_at": stamp, "updated_at": stamp, "incident": "",
            "history": [_entry(actor, "draft", "Paiement intégral vérifié. Brouillon interne.")],
        }
        try:
            await self.lots.update_one({"_id": ref}, {"$setOnInsert": lot}, upsert=True)
        except DuplicateKeyError:
            pass  # Une requête concurrente a déjà réservé cette commande.
        stored = await self._get(ref)
        require(stored.get("digest") == lot["digest"] and stored.get("intent_id") == intent,
                "Cette commande est déjà réservée sous d’autres conditions. Rapprochement requis.")
        return [_view(stored)]

    async def confirm(self, lot_id: str, actor: str):
        self._active(sending=True)
        lot = await self._get(lot_id)
        require(lot["status"] == "draft" and actor, "Un brouillon et une confirmation explicite sont requis.")
        require(await self._generation() == lot["generation"],
                "Lot antérieur à une suspension. Rapprochement manuel requis.")
        guard = {"payment_status": "paid"}
        lot = await self._transition(lot, actor, "checking", "Nouvelle validation avant transmission.", guard=guard)
        try:
            order, previous, _ = await _snapshot(self.db, self.cfg["vendor_id"], lot["order_id"])
            eligible(order)
            require(_digest(previous) == lot["digest"], "Commande client modifiée.")
            current = await self.service.requote(deepcopy(lot))
            order, snap, quote = await _snapshot(self.db, self.cfg["vendor_id"], lot["order_id"])
            require(_digest(snap) == lot["digest"] and _digest(quote) == _digest(current),
                    "Offre, adresse, stock ou frais modifiés. Nouvelle validation requise.")
            require(await verify_payment(self.db, order) == lot["intent_id"], "Règlement modifié.")
            self._active(sending=True)
            require(await self._generation() == lot["generation"], "Approvisionnement suspendu.")
            _check_quote(quote, snap["quantity"])
        except Exception as exc:
            detail = "Contrôle de la commande, du prix, du stock ou du paiement non concluant."
            if isinstance(exc, HTTPException) and exc.status_code == 409:
                detail = "Conditions de vente ou de règlement modifiées. Rapprochement requis."
            await self._transition(lot, actor, "blocked", detail, extra={"incident": detail})
            raise HTTPException(409, detail) from None
        lot = await self._transition(lot, actor, "sending", "Transmission autorisée, paiement manuel.",
                                     guard=guard)
        return _view(await self._dispatch(lot, actor, self.service.send))

    async def _dispatch(self, lot, actor, send):
        # Dès cet instant, une interruption peut masquer la création d'un achat.
        # Aucun rappel de send n'est permis, même après redémarrage.
        if not self.simulation:
            # Le statut et le remboursement peuvent changer après le calcul du fret.
            guard = await self.db.alibaba_stripe_proofs.find_one({"_id": lot["intent_id"]})
            order = await self.db.orders.find_one({"id": lot["order_id"]})
            try:
                eligible(order)
                require(guard and not guard.get("reversed") and not order.get("primacop_incident")
                        and _digest(order.get("primacop")) == lot["digest"],
                        "Vente ou paiement modifié.")
            except HTTPException:
                message = "Vente ou paiement modifié. Envoi interrompu."
                return await self._transition(lot, actor, "blocked", message, extra={"incident": message})
        try:
            answer = await send(deepcopy(lot))
        except asyncio.CancelledError:
            await self._uncertain(lot, actor)
            raise
        except AlibabaError as exc:
            if exc.uncertain or exc.code not in {"permission", "quota", "business", "signature",
                                                "forbidden", "reconnect", "paused"}:
                return await self._uncertain(lot, actor)
            return await self._transition(lot, actor, "rejected", exc.message,
                                          extra={"incident": exc.message})
        except Exception:
            return await self._uncertain(lot, actor)
        answer = answer if isinstance(answer, dict) else {}
        external = answer.get("alibaba_order_id")
        if answer.get("rejected") is True and not external:
            reason = "Refus fournisseur. Vérifiez le devis, le stock et les droits."
            return await self._transition(lot, actor, "rejected", reason, extra={"incident": reason})
        if not _valid_id(external) or answer.get("rejected"):
            return await self._uncertain(lot, actor)
        return await self._transition(
            lot, actor, "sent", "Commande référencée. Aucun débit fournisseur effectué par la centrale.",
            extra={"alibaba_order_id": external, "supplier_payment_status": "manual_required"})

    async def _uncertain(self, lot, actor):
        return await self._transition(lot, actor, "uncertain", ERROR,
                                      extra={"incident": ERROR, "supplier_payment_status": "unknown"})

    async def reconcile(self, lot_id: str, actor: str):
        self._active()
        require(not self.simulation, "Lot de simulation isolé.", 403)
        lot = await self._get(lot_id)
        if lot["status"] in ("sending", "checking") and (
                datetime.now(timezone.utc) - _date(lot["updated_at"]) > timedelta(minutes=10)):
            if lot["status"] == "sending":
                lot = await self._uncertain(lot, actor)
            else:
                lot = await self._transition(lot, actor, "blocked", "Contrôle interrompu. Examen manuel requis.")
        order = await self.db.orders.find_one({"id": lot["order_id"]})
        try:
            require(await verify_payment(self.db, order) == lot["intent_id"], "Paiement différent.")
        except HTTPException as exc:
            if exc.status_code == 503:
                raise
            await hold_payment(self.db, lot["intent_id"])
        return _view(await self._get(lot_id))

    async def track(self, lot_id: str, actor: str):
        self._active()
        require(not self.simulation, "Lot de simulation isolé.", 403)
        lot = await self._get(lot_id)
        require(lot["status"] in (*SENT, "uncertain"), "Aucun achat à suivre.")
        try:
            data = await self.service.tracking(deepcopy(lot))
        except Exception:
            raise HTTPException(503, "Suivi indisponible. Rapprochez la référence sans renvoyer l’achat.") from None
        return _view(await self._merge(lot, actor, data))

    async def _merge(self, lot, actor, data):
        require(isinstance(data, dict), "Réponse de suivi non reconnue.")
        external = data.get("alibaba_order_id", lot["alibaba_order_id"])
        require(_valid_id(external) and lot["alibaba_order_id"] in (None, external),
                "Achat non rapproché. Aucun nouvel envoi possible.")
        parcels = _safe_parcels(lot["parcels"], data.get("parcels", []))
        complete = bool(parcels) and all(p["status"] == "delivered" for p in parcels)
        status = "sent"
        if complete and data.get("status") == "delivered":
            status = "delivered"
        elif any(p["status"] == "delivered" for p in parcels) or data.get("status") == "partial":
            status = "partial"
        if lot["status"] == "delivered" and parcels == lot["parcels"]:
            status = "delivered"
        if lot["status"] == "partial" and status == "sent":
            status = "partial"
        extra = {"parcels": parcels, "alibaba_order_id": external}
        if lot["status"] == "uncertain":
            extra["incident"] = "" if lot["payment_status"] != "review" else lot["incident"]
        if any(p["status"] == "returned" for p in parcels):
            extra.update(after_sales="open", incident="Retour signalé. Vérifier le traitement SAV.")
        elif any(p["status"] == "delayed" for p in parcels) and not lot.get("after_sales"):
            extra.update(incident="Retard de livraison signalé.")
        elif not lot.get("after_sales"):
            extra.update(incident="")
        if lot["delivery_mode"] == "groupage" and status == "delivered":
            extra["warehouse_received"] = True
            status = "partial"
        if all(lot.get(k) == v for k, v in extra.items()) and status == lot["status"]:
            return lot
        return await self._transition(lot, actor, status, "Suivi du transport actualisé.",
                                      extra=extra, guard={"updated_at": lot["updated_at"]})

    async def customer(self, order_id, org_id):
        """Le serveur déduit org_id de l'adhésion, jamais d'un champ transmis par le client."""
        self._active()
        require(not self.simulation and org_id and await self.db.orders.find_one(
            {"id": order_id, "org_id": org_id}, {"_id": 1}), "Commande introuvable.", 404)
        lot = await self.lots.find_one({"order_id": order_id, **self._scope()})
        require(lot, "Suivi non disponible.", 404)
        return {"order_id": order_id, "status": lot["status"] if lot["status"] in SENT else "pending",
                "warehouse_received": bool(lot.get("warehouse_received")),
                "parcels": _safe_parcels([], lot["parcels"])}

    async def simulate(self, actor: str):
        self._active()
        require(self.simulation, "Simulation réservée au mode dédié.", 403)
        from .orders_sim import simulate
        return await simulate(self, actor)


def _valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", value))
