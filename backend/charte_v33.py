"""Charte de Valorisation & Tarification Coopérative v3.3 (Édition DROM).

Centralise les règles métier synchronisées sur la Charte :
- Taux cumulés B2C par filière (contribution administrative + 0,50 % infrastructure numérique).
- Verrous d'accès PRO / GROSSISTE DROM et AMBASSADEUR / FLOTTE (solde ou flux 90 j).
- Contributions logistiques par palier (5,5 % / 3,5 % / 2,5 %, plafond 3 % les 90 1ers jours ESSENTIEL).
- Remise -8 % « Lot de 3 » (condition : remise fournisseur >= 8 %).
- Cashback COOP'ACT (+4 % / +5 % UCC).

Aucune valeur monétaire n'est attachée aux UCC/CREDI'SCOP : unités internes de service.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# --- Taux cumulés B2C par filière (admin filière + 0,50 % infrastructure numérique) ---------
# mention légale : « Prix TTC incluant la contribution solidaire de gestion et d'infrastructure coopérative »
B2C_MENTION = "Prix TTC incluant la contribution solidaire de gestion et d'infrastructure coopérative"
B2C_RATES = {
    "NUMERISCOP": 1.25,   # Services Intellectuels & IT (0,75 + 0,50)
    "ADMINISCOP": 1.25,
    "FORMASCOP": 1.50,    # Formation & Compétences (1,00 + 0,50)
    "AGROSCOP": 1.75,     # Agroalimentaire & Circuit Court (1,25 + 0,50)
    "LOGISCOP": 2.00,     # Logistique, Fret & Import (1,50 + 0,50)
    "BATISCOP": 2.50,     # Bâtiment, Énergie & Bois (2,00 + 0,50)
    "ENERGIESCOP": 2.50,
    "DEFAULT": 1.75,
}

# --- Verrous d'accès (solde UCC OU flux glissant 90 j) --------------------------------------
TIER_ESSENTIEL = "ESSENTIEL"
TIER_PRO = "PRO_GROSSISTE_DROM"
TIER_AMBASSADEUR = "AMBASSADEUR_FLOTTE"
TIER_THRESHOLDS = {
    TIER_PRO: {"balance_ucc": 2200, "flow_90d_ucc": 3500},
    TIER_AMBASSADEUR: {"balance_ucc": 6500, "flow_90d_ucc": 10000},
}
# Contributions logistiques par palier (%)
LOGISTICS_RATES = {
    TIER_ESSENTIEL: 5.5,
    TIER_PRO: 3.5,
    TIER_AMBASSADEUR: 2.5,
}
ESSENTIEL_CAP_FIRST_90D = 3.0   # contribution logistique plafonnée à 3 % les 90 1ers jours (ESSENTIEL)

# --- Remise -8 % « Lot de 3 » ---------------------------------------------------------------
LOT3_DISCOUNT_PCT = 8.0
LOT3_MIN_SUPPLIER_DISCOUNT_PCT = 8.0  # condition : remise fournisseur >= 8 %

# --- Cashback COOP'ACT (UCC) ----------------------------------------------------------------
CASHBACK_PRO_PCT = 4.0
CASHBACK_AMBASSADEUR_PCT = 5.0

# --- Packs NUMÉRI'SCOP « Mise en Ligne & Catalogue Marchand » -------------------------------
NUMERISCOP_PACKS = [
    {"code": "NUMERISCOP_PACK_STARTER", "label": "Pack Mise en Ligne — Starter",
     "units": 150, "desc": "Création de votre boutique LOLODRIVE Pro : fiche enseigne, logo, 10 fiches produits."},
    {"code": "NUMERISCOP_PACK_CATALOG", "label": "Pack Catalogue Marchand — Croissance",
     "units": 250, "desc": "Boutique enrichie : jusqu'à 40 fiches produits, photos optimisées, mise en avant filière."},
    {"code": "NUMERISCOP_PACK_PREMIUM", "label": "Pack Catalogue Marchand — Premium",
     "units": 350, "desc": "Catalogue complet : fiches illimitées, shooting produits, accompagnement NUMÉRI'SCOP dédié."},
]


def b2c_rate(filiere: str) -> float:
    return B2C_RATES.get((filiere or "").upper().replace("'", "").replace(" ", ""), B2C_RATES["DEFAULT"])


async def compute_tier(db, user_id: str) -> str:
    """Palier d'accès selon le solde UCC ou le flux glissant 90 j (le plus favorable).
    Charte v3.3 DROM : le statut sociétaire (OSC-PM/OSC-PP) lu dans le JWT SSO CMC donne accès
    au palier PRO/GROSSISTE par défaut (les partenaires externes OSC-PART restent ESSENTIEL sauf
    seuil UCC atteint)."""
    # Statut sociétaire (lu dans le JWT SSO)
    user = await db.users.find_one({"id": user_id}, {"_id": 0, "cmc_societaire_status": 1})
    soc = (user or {}).get("cmc_societaire_status") or "OSC-PART"
    wallet = await db.lolodrive_wallets.find_one({"user_id": user_id}, {"_id": 0, "balance_uc": 1})
    balance = (wallet or {}).get("balance_uc", 0)
    since = datetime.now(timezone.utc) - timedelta(days=90)
    flow = 0
    async for e in db.lolodrive_wallet_ledger.find(
            {"wallet_id": (wallet or {}).get("id"), "type": "CREDIT", "created_at": {"$gte": since}},
            {"_id": 0, "amount_uc": 1}):
        flow += e.get("amount_uc", 0)
    # Palier par seuil UCC (le plus élevé)
    tier = TIER_ESSENTIEL
    for t in (TIER_AMBASSADEUR, TIER_PRO):
        th = TIER_THRESHOLDS[t]
        if balance >= th["balance_ucc"] or flow >= th["flow_90d_ucc"]:
            tier = t
            break
    # Statut sociétaire : accès au palier PRO minimum (sauf si AMBASSADEUR déjà atteint)
    if soc in ("OSC-PM", "OSC-PP") and tier == TIER_ESSENTIEL:
        tier = TIER_PRO
    return tier


async def logistics_rate(db, user_id: str) -> float:
    """Contribution logistique (%) selon le palier, avec plafond 3 % les 90 1ers jours ESSENTIEL."""
    tier = await compute_tier(db, user_id)
    if tier == TIER_ESSENTIEL:
        wallet = await db.lolodrive_wallets.find_one({"user_id": user_id}, {"_id": 0, "created_at": 1})
        created = (wallet or {}).get("created_at")
        if created and isinstance(created, datetime):
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - created < timedelta(days=90):
                return ESSENTIEL_CAP_FIRST_90D
    return LOGISTICS_RATES[tier]


def lot3_eligible(product: dict) -> bool:
    """Remise -8 % Lot de 3 applicable si la remise fournisseur du produit est >= 8 %."""
    supplier_discount = float(product.get("supplier_discount_pct") or 0)
    return bool(product.get("image_lot3")) and supplier_discount >= LOT3_MIN_SUPPLIER_DISCOUNT_PCT


def lot3_discount_cents(product: dict, qty: int, unit_price_cents: int) -> int:
    """Montant de remise (centimes) pour un Lot de 3 éligible."""
    if not lot3_eligible(product) or qty < 3:
        return 0
    lots = qty // 3
    return int(round(lots * 3 * unit_price_cents * LOT3_DISCOUNT_PCT / 100))


async def cashback_ucc(db, user_id: str, amount_cents: int) -> int:
    """Cashback COOP'ACT en UCC selon le palier (+5 % AMBASSADEUR, +4 % sinon). 1 UCC = 1 € dépensé."""
    tier = await compute_tier(db, user_id)
    pct = CASHBACK_AMBASSADEUR_PCT if tier == TIER_AMBASSADEUR else CASHBACK_PRO_PCT
    return int(round((amount_cents / 100.0) * pct / 100))


async def seed_numeriscop_packs(db) -> None:
    """Enregistre les Packs NUMÉRI'SCOP dans le catalogue de services fermé (idempotent)."""
    for p in NUMERISCOP_PACKS:
        await db.service_catalog_items.update_one(
            {"code": p["code"]},
            {"$setOnInsert": {"id": str(uuid.uuid4()), "code": p["code"], "label": p["label"],
                              "units": p["units"], "desc": p["desc"], "active": True,
                              "audience": "lolodrive_pro"}},
            upsert=True)
    logger.info("Charte v3.3 : %d packs NUMÉRI'SCOP enregistrés", len(NUMERISCOP_PACKS))
