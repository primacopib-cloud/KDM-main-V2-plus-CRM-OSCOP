"""API Charte v3.3 DROM : packs NUMÉRI'SCOP (débit UCC), palier d'accès, taux et mention B2C."""
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from charte_v33 import (B2C_MENTION, LOGISTICS_RATES, NUMERISCOP_PACKS, TIER_AMBASSADEUR,
                        TIER_ESSENTIEL, TIER_PRO, TIER_THRESHOLDS, b2c_rate,
                        compute_tier, logistics_rate)
from core_deps import get_current_user
from db import get_database
from lolodrive_checkout_apply import _get_or_create_wallet

logger = logging.getLogger(__name__)
charte_router = APIRouter(prefix="/api/charte", tags=["charte-v33"])

TIER_LABELS = {TIER_ESSENTIEL: "Essentiel", TIER_PRO: "PRO / Grossiste DROM",
               TIER_AMBASSADEUR: "Ambassadeur / Flotte"}


@charte_router.get("/packs")
async def list_packs():
    """Catalogue public des Packs NUMÉRI'SCOP « Mise en Ligne & Catalogue Marchand »."""
    return {"packs": NUMERISCOP_PACKS, "unit": "UCC"}


@charte_router.get("/b2c-disclaimer")
async def b2c_disclaimer():
    """Mention légale B2C (Art. L.112-1 C. consom.) + taux cumulés par filière."""
    return {"mention": B2C_MENTION}


@charte_router.get("/my-tier")
async def my_tier(user: dict = Depends(get_current_user)):
    """Palier d'accès de l'utilisateur (solde UCC ou flux 90 j) + contribution logistique + statut sociétaire."""
    db = get_database()
    tier = await compute_tier(db, user["id"])
    rate = await logistics_rate(db, user["id"])
    wallet = await _get_or_create_wallet(user["id"])
    # Statut sociétaire lu dans le JWT SSO CMC (associates/siret/college) — Charte v3.3 DROM.
    fresh = await db.users.find_one({"id": user["id"]},
                                    {"_id": 0, "cmc_societaire_status": 1, "cmc_college": 1, "cmc_siret": 1})
    soc = (fresh or {}).get("cmc_societaire_status") or "OSC-PART"
    is_societaire = soc in ("OSC-PM", "OSC-PP")
    return {
        "tier": tier, "tier_label": TIER_LABELS[tier], "balance_ucc": wallet.get("balance_uc", 0),
        "logistics_rate_pct": rate,
        "cashback_pct": 5.0 if tier == TIER_AMBASSADEUR else 4.0,
        "logistics_rates": LOGISTICS_RATES, "thresholds": TIER_THRESHOLDS,
        "societaire_status": soc, "is_societaire": is_societaire,
        "college": (fresh or {}).get("cmc_college"),
        "siret": (fresh or {}).get("cmc_siret"),
    }


@charte_router.post("/packs/{code}/purchase")
async def purchase_pack(code: str, user: dict = Depends(get_current_user)):
    """Achat d'un Pack NUMÉRI'SCOP avec débit UCC réel du wallet de l'utilisateur."""
    pack = next((p for p in NUMERISCOP_PACKS if p["code"] == code), None)
    if not pack:
        raise HTTPException(status_code=404, detail="Pack introuvable")
    db = get_database()
    wallet = await _get_or_create_wallet(user["id"])
    units = pack["units"]
    # Débit atomique : refuse si le solde est insuffisant.
    res = await db.lolodrive_wallets.update_one(
        {"id": wallet["id"], "balance_uc": {"$gte": units}},
        {"$inc": {"balance_uc": -units}, "$set": {"updated_at": datetime.now(timezone.utc)}})
    if not res.matched_count:
        fresh = await db.lolodrive_wallets.find_one({"id": wallet["id"]}, {"_id": 0, "balance_uc": 1})
        raise HTTPException(
            status_code=409,
            detail=f"Solde insuffisant : ce pack coûte {units} UCC, votre solde est de {(fresh or {}).get('balance_uc', 0)} UCC.")
    await db.lolodrive_wallet_ledger.insert_one({
        "id": str(uuid.uuid4()), "wallet_id": wallet["id"], "type": "DEBIT",
        "amount_uc": units, "reason": f"NUMERISCOP_PACK:{code}",
        "created_at": datetime.now(timezone.utc)})
    await db.numeriscop_orders.insert_one({
        "id": str(uuid.uuid4()), "user_id": user["id"], "pack_code": code,
        "pack_label": pack["label"], "units": units, "status": "ACTIVE",
        "created_at": datetime.now(timezone.utc).isoformat()})
    fresh = await db.lolodrive_wallets.find_one({"id": wallet["id"]}, {"_id": 0, "balance_uc": 1})
    logger.info("Pack %s acheté par %s (-%d UCC)", code, user.get("email"), units)
    return {"success": True, "pack": pack["label"], "units_debited": units,
            "balance_ucc": (fresh or {}).get("balance_uc", 0),
            "message": f"{pack['label']} activé — notre équipe NUMÉRI'SCOP vous contacte pour la mise en ligne de votre boutique."}


@charte_router.get("/my-packs")
async def my_packs(user: dict = Depends(get_current_user)):
    """Packs NUMÉRI'SCOP déjà activés par l'utilisateur."""
    db = get_database()
    orders = await db.numeriscop_orders.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(50)
    return {"orders": orders}
