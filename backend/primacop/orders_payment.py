"""Preuve privée du paiement KDMARCHÉ. Seules des lectures sont faites sur Stripe.

Un webhook valide est un indice durable. Chaque préparation et chaque confirmation
font aussi relire le paiement et la dernière charge sur le compte marchand.
Aucun événement Stripe n'appelle un endpoint de commande Alibaba.
"""
import json
import os
import re
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException


def now():
    return datetime.now(timezone.utc).isoformat()


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def _account():
    account = os.getenv("STRIPE_KDMARCHE_ACCOUNT_ID", "")
    require(os.getenv("STRIPE_MODE", "").strip().lower() == "live"
            and re.fullmatch(r"acct_[a-zA-Z0-9]+", account),
            "Compte de paiement KDMARCHÉ en production non vérifié.", 503)
    return account


def _decode(payload, signature):
    secret = os.getenv("ALIBABA_STRIPE_WEBHOOK_SECRET")
    require(secret, "Signature du point de notification KDMARCHÉ non configurée.", 503)
    require(signature and 0 < len(payload) < 1_000_000, "Notification Stripe incomplète.", 400)
    try:
        import stripe

        stripe.Webhook.construct_event(payload, signature, secret, tolerance=300)
        return json.loads(payload)
    except ImportError:
        raise HTTPException(503, "Bibliothèque Stripe indisponible.") from None
    except Exception:
        raise HTTPException(400, "Notification Stripe ou signature invalide.") from None


async def record_payment(db, payload: bytes, signature: str):
    """Réduire les événements signés à une seule preuve par intention de paiement.

    Les indicateurs d'annulation et de remboursement sont irréversibles, quel que
    soit l'ordre de réception. Ne jamais journaliser de requête ou de clé.
    """
    event = _decode(payload, signature)
    account = _account()
    require(isinstance(event, dict) and event.get("livemode") is True
            and event.get("account", account) == account, "Environnement ou marchand incorrect.", 400)
    kind = event.get("type")
    obj = (event.get("data") or {}).get("object") or {}
    event_id = event.get("id")
    require(isinstance(event_id, str) and event_id.startswith("evt_")
            and isinstance(obj, dict), "Notification Stripe invalide.", 400)
    recognized = {"received": True}
    reverse = kind in {"refund.created", "charge.refunded", "charge.dispute.created",
                       "payment_intent.canceled"}
    if kind not in {"payment_intent.succeeded", "checkout.session.completed",
                    "checkout.session.async_payment_succeeded"} and not reverse:
        return recognized
    intent_id = obj.get("id") if kind.startswith("payment_intent.") else obj.get("payment_intent")
    if not isinstance(intent_id, str) or not re.fullmatch(r"pi_[a-zA-Z0-9]+", intent_id):
        # Certains événements du compte n'ont pas d'intention de paiement.
        return recognized
    key = {"_id": intent_id}
    if reverse:
        await db.alibaba_stripe_proofs.update_one(
            key, {"$set": {"reversed": True, "reversal_event": event_id}}, upsert=True)
        await hold_payment(db, intent_id)
        return recognized
    is_session = kind.startswith("checkout.")
    meta = obj.get("metadata") or {}
    order_id = meta.get("order_id")
    amount = obj.get("amount_total" if is_session else "amount_received")
    if not (isinstance(order_id, str) and order_id and obj.get("livemode") is True
            and not meta.get("installment_number") and obj.get("currency") == "eur"
            and type(amount) is int and amount > 0):
        return recognized
    if is_session:
        if obj.get("payment_status") != "paid" or obj.get("mode") != "payment":
            return recognized
    elif obj.get("status") != "succeeded":
        return recognized
    sale = await db.orders.find_one({"id": order_id, "primacop.vendor_id": {"$exists": True}},
                                   {"_id": 1})
    if not sale:
        return recognized
    # Une seconde notification ne remplace jamais l'identité de la première.
    fields = {"account_id": account, "order_id": order_id, "amount": amount,
              "event_id": event_id, "at": now()}
    await db.alibaba_stripe_proofs.update_one(key, {"$setOnInsert": fields}, upsert=True)
    # Si un remboursement arrive en premier, conserver son alerte et compléter
    # uniquement le rattachement pour permettre le rapprochement périodique.
    await db.alibaba_stripe_proofs.update_one(
        {**key, "reversed": True, "order_id": {"$exists": False}}, {"$set": fields})
    return recognized


async def hold_payment(db, intent_id):
    """Mettre en attente avant envoi. Après envoi, ouvrir un dossier SAV distinct."""
    at = now()
    for statuses, sent in ((["draft", "checking", "blocked", "rejected"], False),
                           (["sending", "sent", "uncertain", "partial", "delivered"], True)):
        reason = "SAV à traiter. Vérifier les deux commandes." if sent else "Paiement annulé ou contesté."
        update = {"payment_status": "review", "incident": reason, "updated_at": at}
        if sent:
            update["after_sales"] = "open"
        else:
            update["status"] = "blocked"
        await db.alibaba_lots.update_many(
            {"intent_id": intent_id, "payment_status": "paid", "status": {"$in": statuses}},
            {"$set": update, "$push": {"history": {
                "at": at, "actor": "KDMARCHÉ", "status": "review", "message": reason,
            }}})


def eligible(order):
    """Un statut local seul ne peut ni autoriser un achat ni prouver un règlement."""
    require(isinstance(order, dict) and order.get("status") in {"PENDING", "CONFIRMED", "PAID"}
            and order.get("payment_status") in {None, "succeeded", "paid", "pending"}
            and order.get("payment_method") in {None, "card", "stripe", "stripe_checkout"}
            and type(order.get("total_ttc_cents")) is int and order["total_ttc_cents"] > 0
            and not any(order.get(k) for k in (
                "cancelled_at", "canceled_at", "refunded_at", "amount_refunded_cents", "is_installment",
                "installment_plan", "cash_on_delivery", "payment_at_delivery", "is_cod",
                "credit", "deposit_cents", "disputed", "refund_pending",
            )), "Commande annulée ou mode de règlement non admissible.")


async def _stripe_read(session_id, intent_id, account):
    """Interroger l'API via la clé explicitement dédiée au compte marchand."""
    from stripe_accounts import get_stripe_key
    key = get_stripe_key("kdmarche") if os.getenv("STRIPE_KDMARCHE_LIVE_KEY") else None
    require(key and key == os.getenv("STRIPE_KDMARCHE_LIVE_KEY"),
            "Clé de paiement dédiée à KDMARCHÉ requise.", 503)
    require(not session_id or re.fullmatch(r"cs_live_[a-zA-Z0-9_]+", session_id),
            "Session de paiement non admissible.")
    try:
        async with httpx.AsyncClient(base_url="https://api.stripe.com/v1/",
                                     headers={"Authorization": "Bearer " + key},
                                     follow_redirects=False, timeout=8) as client:
            owner = (await client.get("account")).raise_for_status().json()
            require(owner.get("id") == account, "Le bénéficiaire du paiement est incorrect.")
            session = None
            if session_id:
                session = (await client.get("checkout/sessions/" + session_id)).raise_for_status().json()
                pi = session.get("payment_intent")
                require(not intent_id or pi == intent_id, "Intention et session de paiement incohérentes.")
                intent_id = pi
            require(isinstance(intent_id, str) and re.fullmatch(r"pi_[a-zA-Z0-9]+", intent_id),
                    "Intention de paiement manquante.")
            response = await client.get("payment_intents/" + intent_id,
                                        params={"expand[]": "latest_charge"})
            intent = response.raise_for_status().json()
            require(intent.get("id") == intent_id, "Référence de règlement incorrecte.")
            return session, intent
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Vérification Stripe indisponible. Aucune transmission.") from None


async def verify_payment(db, order):
    """Rapprocher commande, événement signé et lecture actuelle sur le compte du marchand."""
    eligible(order)
    account = _account()
    session_id, intent_id = order.get("stripe_session_id"), order.get("stripe_payment_intent_id")
    require(session_id or intent_id, "Preuve Stripe absente.")
    session, pi = await _stripe_read(session_id, intent_id, account)
    amount, order_id = order["total_ttc_cents"], order["id"]
    if session_id:
        require(session and session.get("id") == session_id and session.get("livemode") is True
                and session.get("status") == "complete" and session.get("payment_status") == "paid"
                and session.get("mode") == "payment" and session.get("currency") == "eur"
                and session.get("payment_intent") == pi.get("id")
                and session.get("client_reference_id", order_id) == order_id
                and (session.get("metadata") or {}).get("order_id") == order_id
                and session.get("amount_total") == amount, "Session de paiement non rapprochée.")
    meta = pi.get("metadata") or {}
    charge = pi.get("latest_charge")
    require(pi.get("id") and (not intent_id or pi["id"] == intent_id)
            and pi.get("livemode") is True and pi.get("status") == "succeeded"
            and pi.get("currency") == "eur" and pi.get("amount") == pi.get("amount_received") == amount
            and meta.get("order_id") == order_id and not meta.get("installment_number")
            and meta.get("order_number") == order.get("order_number")
            and not pi.get("transfer_data") and not pi.get("on_behalf_of"),
            "Paiement intégral de cette commande non établi.")
    require(isinstance(charge, dict) and charge.get("livemode") is True
            and charge.get("payment_intent") == pi["id"] and charge.get("currency") == "eur"
            and charge.get("amount_captured") == charge.get("amount") == amount
            and charge.get("paid") is True and charge.get("captured") is True
            and charge.get("amount_refunded") == 0 and charge.get("refunded") is False
            and charge.get("disputed") is False and not charge.get("transfer_data")
            and not charge.get("destination") and not charge.get("on_behalf_of")
            and (charge.get("payment_method_details") or {}).get("type") == "card",
            "Débit non validé, contesté ou remboursé.")
    proof = await db.alibaba_stripe_proofs.find_one({"_id": pi["id"]})
    require(proof and proof.get("event_id") and not proof.get("reversed")
            and proof.get("account_id") == account and proof.get("order_id") == order_id
            and proof.get("amount") == amount, "Notification signée absente ou paiement suspendu.")
    require(not await db.alibaba_stripe_proofs.find_one(
        {"order_id": order_id, "_id": {"$ne": pi["id"]}}, {"_id": 1}),
        "Plusieurs règlements pour cette commande. Contrôle KDMARCHÉ requis.")
    return pi["id"]
