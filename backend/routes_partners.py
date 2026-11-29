"""Auto-référencement Partenaire/Fournisseur externe + synchronisation CMC (fiches & identifiants).

- Dossier public : SIRET (14 chiffres, Luhn), raison sociale, filière, catalogue/tarifs, Kbis + URSSAF.
- SAS bloquant : statut EN_VERIFICATION — aucune mise en ligne d'offre possible avant validation admin.
- Webhook CMC : fiche PARTENAIRE_EXTERNE (réf. OSC-PART-…, identifiant siret-…) à la soumission et à la validation,
  en cohérence avec les flux associés (OSC-PM-…) et établissements internes (siret-903459139…).
"""
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from db import get_database
from lolodrive_helpers import require_admin
from routes_spots import get_object, put_object, APP_PREFIX

logger = logging.getLogger(__name__)
partners_router = APIRouter(prefix="/api", tags=["partners"])

FILIERES = ["Alimentaire & épicerie", "Fruits & légumes", "Boissons", "Hygiène & entretien",
            "Artisanat & fabrication locale", "Services", "Autre"]
MAX_DOC = 10 * 1024 * 1024


def _luhn_siret(siret: str) -> bool:
    """SIRET : 14 chiffres, clé de Luhn (variante SIRET : doublement sans plafonnement sur positions paires)."""
    if not siret.isdigit() or len(siret) != 14:
        return False
    total = 0
    for i, ch in enumerate(siret):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    # SIREN de La Poste (356…*) tolère un Luhn non nul ; on applique le Luhn standard SIRET
    return total % 10 == 0 or siret.startswith("356000000")


async def _notify_cmc_partner(db, partner: dict, event: str) -> None:
    """Fiche partenaire vers la CMC (statut PARTENAIRE_EXTERNE pour imputation comptabilité tiers EUR)."""
    from cmc_sync import CMC_BASE
    import hashlib
    import hmac
    import json
    import os
    import httpx
    payload = {
        "kind": "PARTENAIRE_EXTERNE", "event": event,
        "partner_ref": partner["ref"], "siret_id": f"siret-{partner['siret']}",
        "raison_sociale": partner["raison_sociale"], "filiere": partner["filiere"],
        "statut": "PARTENAIRE_EXTERNE", "dossier_statut": partner["status"],
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        secret = os.environ.get("CENTRALE_SYNC_SECRET", "")
        body = json.dumps(payload, ensure_ascii=False).encode()
        sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(f"{CMC_BASE}/api/webhooks/centrale-partners", content=body,
                             headers={"Content-Type": "application/json",
                                      "X-Centrale-Signature": f"sha256={sig}"})
        status, http_status, err = ("SENT" if r.status_code < 300 else "FAILED"), r.status_code, None
    except Exception as exc:
        status, http_status, err = "FAILED", None, str(exc)[:300]
        logger.warning("Webhook CMC partenaire %s échoué: %s", partner["ref"], exc)
    await db.cmc_sync_events.insert_one({
        "id": str(uuid.uuid4()), "kind": "PARTNER", "source": "partner_application",
        "invoice_ref": partner["ref"], "partner": payload, "status": status,
        "http_status": http_status, "error": err,
        "created_at": datetime.now(timezone.utc).isoformat()})


@partners_router.post("/partners/apply")
async def partner_apply(
    siret: str = Form(...), raison_sociale: str = Form(...), filiere: str = Form(...),
    catalogue: str = Form(""), kbis: UploadFile = Form(...), urssaf: UploadFile = Form(...),
):
    siret = siret.replace(" ", "")
    if not _luhn_siret(siret):
        raise HTTPException(status_code=400, detail="SIRET invalide (14 chiffres attendus, clé de contrôle vérifiée).")
    raison_sociale = raison_sociale.strip()[:120]
    if len(raison_sociale) < 2:
        raise HTTPException(status_code=400, detail="Raison sociale requise.")
    if filiere not in FILIERES:
        raise HTTPException(status_code=400, detail="Filière d'activité inconnue.")
    db = get_database()
    if await db.supplier_applications.find_one({"siret": siret, "status": {"$ne": "REFUSE"}}):
        raise HTTPException(status_code=409, detail="Un dossier existe déjà pour ce SIRET — notre équipe vous recontacte.")
    docs = {}
    for kind, up in (("kbis", kbis), ("urssaf", urssaf)):
        if not (up.filename or "").lower().endswith((".pdf", ".jpg", ".jpeg", ".png")):
            raise HTTPException(status_code=400, detail=f"{kind.upper()} : PDF ou image uniquement.")
        data = await up.read()
        if not data or len(data) > MAX_DOC:
            raise HTTPException(status_code=413, detail=f"{kind.upper()} : fichier vide ou supérieur à 10 Mo.")
        path = f"{APP_PREFIX}/partners/{siret}_{kind}_{uuid.uuid4().hex[:6]}"
        try:
            await run_in_threadpool(put_object, path, data,
                                    up.content_type or "application/octet-stream")
        except Exception as exc:
            logger.error("Upload %s partenaire %s échoué: %s", kind, siret, exc)
            raise HTTPException(status_code=502, detail="Stockage indisponible — réessayez dans un instant.")
        docs[kind] = {"path": path, "filename": up.filename, "content_type": up.content_type}
    ref = f"OSC-PART-{uuid.uuid4().hex[:8].upper()}"
    partner = {
        "id": str(uuid.uuid4()), "ref": ref, "siret": siret,
        "raison_sociale": raison_sociale, "filiere": filiere,
        "catalogue_tarifs": catalogue.strip()[:4000], "docs": docs,
        "status": "EN_VERIFICATION", "statut_cmc": "PARTENAIRE_EXTERNE",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.supplier_applications.insert_one(partner)
    await _notify_cmc_partner(db, partner, "SOUMISSION")
    return {"ok": True, "ref": ref, "status": "EN_VERIFICATION",
            "message": "Dossier reçu — en cours de vérification. Aucune mise en ligne d'offre n'est possible avant validation."}


@partners_router.get("/admin/partners")
async def admin_partners(admin: dict = Depends(require_admin)):
    db = get_database()
    items = await db.supplier_applications.find({}, {"_id": 0, "docs.path": 0}).sort("created_at", -1).to_list(100)
    return {"partners": items}


@partners_router.get("/admin/partners/{partner_id}/doc/{kind}")
async def admin_partner_doc(partner_id: str, kind: str, admin: dict = Depends(require_admin)):
    if kind not in ("kbis", "urssaf"):
        raise HTTPException(status_code=404, detail="Document inconnu")
    db = get_database()
    p = await db.supplier_applications.find_one({"id": partner_id}, {"_id": 0, "docs": 1})
    doc = (p or {}).get("docs", {}).get(kind)
    if not doc:
        raise HTTPException(status_code=404, detail="Document introuvable")
    data, ctype = await run_in_threadpool(get_object, doc["path"])
    return Response(content=data, media_type=ctype,
                    headers={"Content-Disposition": f'inline; filename="{doc["filename"]}"'})


@partners_router.post("/admin/partners/{partner_id}/validate")
async def admin_partner_validate(partner_id: str, admin: dict = Depends(require_admin)):
    db = get_database()
    res = await db.supplier_applications.update_one(
        {"id": partner_id, "status": "EN_VERIFICATION"},
        {"$set": {"status": "VALIDE", "validated_by": admin.get("email"),
                  "validated_at": datetime.now(timezone.utc).isoformat()}})
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Dossier introuvable ou déjà traité")
    partner = await db.supplier_applications.find_one({"id": partner_id}, {"_id": 0})
    await _notify_cmc_partner(db, partner, "VALIDATION")
    return {"ok": True, "status": "VALIDE"}


@partners_router.post("/admin/partners/{partner_id}/reject")
async def admin_partner_reject(partner_id: str, reason: str = Body("", embed=True),
                               admin: dict = Depends(require_admin)):
    db = get_database()
    res = await db.supplier_applications.update_one(
        {"id": partner_id, "status": "EN_VERIFICATION"},
        {"$set": {"status": "REFUSE", "reject_reason": (reason or "")[:200],
                  "rejected_by": admin.get("email"),
                  "rejected_at": datetime.now(timezone.utc).isoformat()}})
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Dossier introuvable ou déjà traité")
    return {"ok": True, "status": "REFUSE"}
