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
# Types de partenariat → secret de signature webhook CMC dédié (variables d'env, jamais en clair ici)
PARTNERSHIP_TYPES = {
    "FOURNISSEUR_LOLODRIVE_PRO": "LOLODRIVE_PARTNER_SECRET",
    "REPONDEUR_COOPACT": "COOPACT_PARTNER_SECRET",
}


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
        "type_partenariat": partner.get("type_partenariat"),
        "statut": "PARTENAIRE_EXTERNE", "dossier_statut": partner["status"],
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        # Secret de signature dédié au type de partenariat (LOLODRIVE_PARTNER_SECRET / COOPACT_PARTNER_SECRET),
        # repli sur CENTRALE_SYNC_SECRET si non configuré.
        env_key = PARTNERSHIP_TYPES.get(partner.get("type_partenariat"), "")
        secret = os.environ.get(env_key, "") or os.environ.get("CENTRALE_SYNC_SECRET", "")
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


EMAIL_RE = __import__("re").compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def _partner_email(db, partner: dict, kind: str) -> None:
    """Accusé fournisseur : soumission (recu), validation (valide), refus (refuse)."""
    from brevo_service import send_email, _wrap_html
    to = partner.get("email")
    if not to:
        return
    ref, rs = partner["ref"], partner["raison_sociale"]
    if kind == "SOUMISSION":
        subject = f"Candidature reçue — {ref} | KDMARCHÉ × O'SCOP"
        body = (f"<p style='font-size:14px;'>Bonjour,</p>"
                f"<p style='font-size:14px;'>Nous avons bien reçu la candidature de <strong>{rs}</strong> "
                f"(SIRET {partner['siret']}, filière {partner['filiere']}). Votre dossier est "
                f"<strong>en cours de vérification</strong> — aucune mise en ligne d'offre n'est possible avant validation.</p>"
                f"<p style='font-size:14px;'>Référence à conserver : <strong>{ref}</strong>. "
                f"Notre équipe partenariats vous recontacte sous 48 h ouvrées.</p>")
        tag = "supplier-application-ack"
    elif kind == "VALIDATION":
        subject = f"Candidature validée — bienvenue, {rs} !"
        body = (f"<p style='font-size:14px;'>Bonjour,</p>"
                f"<p style='font-size:14px;'>Bonne nouvelle : le dossier de <strong>{rs}</strong> "
                f"(réf. <strong>{ref}</strong>) est <strong style='color:#1E8449;'>validé</strong>. "
                f"Vous êtes désormais <strong>Partenaire vérifié</strong> de la coopérative : "
                f"notre équipe vous contactera très vite pour finaliser votre intégration et la mise en ligne de vos offres.</p>")
        tag = "supplier-application-validated"
    else:
        subject = f"Votre candidature {ref} — réponse"
        reason = f" Motif : {partner['reject_reason']}." if partner.get("reject_reason") else ""
        body = (f"<p style='font-size:14px;'>Bonjour,</p>"
                f"<p style='font-size:14px;'>Après étude, nous ne pouvons pas donner suite à la candidature de "
                f"<strong>{rs}</strong> (réf. <strong>{ref}</strong>) pour le moment.{reason} "
                f"Vous pourrez candidater à nouveau ultérieurement — merci de l'intérêt porté à la coopérative.</p>")
        tag = "supplier-application-rejected"
    try:
        await send_email(to_email=to, to_name=rs, subject=subject,
                         html_content=_wrap_html(subject.split("—")[0].strip(), body), tags=[tag])
        await db.supplier_applications.update_one(
            {"id": partner["id"]},
            {"$set": {f"email_events.{kind.lower()}": datetime.now(timezone.utc).isoformat()}})
    except Exception as exc:
        logger.warning("Email fournisseur %s (%s) échoué: %s", ref, kind, exc)


@partners_router.post("/partners/apply")
async def partner_apply(
    siret: str = Form(...), raison_sociale: str = Form(...), filiere: str = Form(...),
    email: str = Form(...), type_partenariat: str = Form(...), telephone: str = Form(""),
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
    email = email.strip().lower()[:160]
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Adresse email invalide — nécessaire pour le suivi du dossier.")
    if type_partenariat not in PARTNERSHIP_TYPES:
        raise HTTPException(status_code=400, detail="Type de partenariat inconnu.")
    telephone = telephone.strip()[:30]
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
        "raison_sociale": raison_sociale, "filiere": filiere, "email": email,
        "telephone": telephone, "type_partenariat": type_partenariat,
        "catalogue_tarifs": catalogue.strip()[:4000], "docs": docs,
        "status": "EN_VERIFICATION", "statut_cmc": "PARTENAIRE_EXTERNE",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.supplier_applications.insert_one(partner)
    await _notify_cmc_partner(db, partner, "SOUMISSION")
    await _partner_email(db, partner, "SOUMISSION")
    return {"ok": True, "ref": ref, "status": "EN_VERIFICATION",
            "message": "Dossier reçu — en cours de vérification. Aucune mise en ligne d'offre n'est possible avant validation."}


STATUS_PUBLIC = {
    "EN_VERIFICATION": {"label": "En cours de vérification",
                        "hint": "Notre équipe vérifie vos documents (Kbis, attestation URSSAF). Réponse sous 48 h ouvrées."},
    "VALIDE": {"label": "Dossier validé — Partenaire vérifié",
               "hint": "Bienvenue ! Notre équipe vous contacte pour finaliser votre intégration et la mise en ligne de vos offres."},
    "REFUSE": {"label": "Candidature non retenue",
               "hint": "Vous pourrez candidater à nouveau ultérieurement — merci de l'intérêt porté à la coopérative."},
}


@partners_router.get("/partners/track")
async def partner_track(ref: str, email: str):
    """Suivi public d'une candidature par référence OSC-PART + email de contact (sans connexion)."""
    ref = (ref or "").strip().upper()
    email = (email or "").strip().lower()
    db = get_database()
    p = await db.supplier_applications.find_one(
        {"ref": ref, "email": email},
        {"_id": 0, "ref": 1, "raison_sociale": 1, "status": 1, "filiere": 1,
         "type_partenariat": 1, "created_at": 1, "validated_at": 1})
    if not p:
        raise HTTPException(status_code=404, detail="Aucun dossier trouvé pour cette référence et cet email.")
    info = STATUS_PUBLIC.get(p["status"], {"label": p["status"], "hint": ""})
    type_label = {"FOURNISSEUR_LOLODRIVE_PRO": "Fournisseur LOLODRIVE Pro",
                  "REPONDEUR_COOPACT": "Répondeur COOP'ACT"}.get(p.get("type_partenariat"))
    return {"ref": p["ref"], "raison_sociale": p["raison_sociale"], "status": p["status"],
            "status_label": info["label"], "hint": info["hint"],
            "filiere": p.get("filiere"), "type_partenariat": type_label,
            "created_at": p.get("created_at"), "validated_at": p.get("validated_at")}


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
    await _partner_email(db, partner, "VALIDATION")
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
    partner = await db.supplier_applications.find_one({"id": partner_id}, {"_id": 0})
    await _partner_email(db, partner, "REFUS")
    return {"ok": True, "status": "REFUSE"}
