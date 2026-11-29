import { useEffect, useState } from 'react';
import { Building2, Loader2, FileText, Check, X } from 'lucide-react';
import { API, getAuthHeaders } from '../../services/http';

const STATUS_CLS = {
  EN_VERIFICATION: 'text-amber-200 bg-amber-500/20 border-amber-400/40',
  VALIDE: 'text-emerald-200 bg-emerald-500/20 border-emerald-400/40',
  REFUSE: 'text-red-200 bg-red-500/20 border-red-400/40',
};

export const PartnersAdminCard = () => {
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = () => {
    fetch(`${API}/admin/partners`, { credentials: 'include', headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setItems(d?.partners || []))
      .catch(() => setItems([]));
  };
  useEffect(load, []);

  const act = async (id, action) => {
    if (busy) return;
    setBusy(id + action);
    try {
      const r = await fetch(`${API}/admin/partners/${id}/${action}`, {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: action === 'reject' ? JSON.stringify({ reason: 'Dossier incomplet ou non conforme' }) : '{}',
      });
      if (r.ok) load();
    } catch { /* noop */ }
    setBusy(null);
  };

  return (
    <div data-testid="partners-admin-card" className="rounded-2xl p-4 border border-white/10 bg-white/[0.03] mt-4">
      <div className="flex items-center gap-2 mb-2">
        <Building2 size={16} className="text-[#E9CF8E]" />
        <h3 className="text-sm font-bold text-white">Candidatures partenaires externes</h3>
        {(items || []).filter((p) => p.status === 'EN_VERIFICATION').length > 0 && (
          <span data-testid="partners-pending-badge"
            className="px-2 py-0.5 rounded-full text-[9px] font-black bg-amber-500/25 text-amber-200 border border-amber-400/40">
            {items.filter((p) => p.status === 'EN_VERIFICATION').length} en vérification
          </span>
        )}
      </div>
      <p className="text-[10px] text-white/45 mb-3 leading-snug">
        SAS bloquant : aucune mise en ligne d'offre avant validation. Chaque dossier est synchronisé vers la CMC
        (réf. OSC-PART-…, identifiant siret-…, statut PARTENAIRE_EXTERNE).
      </p>
      {items === null && <Loader2 size={14} className="animate-spin text-white/40" />}
      {items !== null && items.length === 0 && (
        <p className="text-[11px] text-white/40" data-testid="partners-empty">Aucune candidature pour l'instant.</p>
      )}
      <div className="space-y-2">
        {(items || []).map((p) => (
          <div key={p.id} data-testid={`partner-row-${p.id}`}
            className="rounded-xl px-3 py-2.5 bg-white/[0.04] border border-white/10">
            <div className="flex items-center gap-2 flex-wrap">
              <p className="text-[12px] font-bold text-white/90 flex-1 min-w-0 truncate">{p.raison_sociale}</p>
              <span className={`px-2 py-0.5 rounded-full text-[9px] font-black border ${STATUS_CLS[p.status] || ''}`}>
                {p.status.replace('_', ' ')}
              </span>
            </div>
            <p className="text-[10px] text-white/45 mt-0.5">
              {p.ref} — siret-{p.siret} — {p.filiere}
            </p>
            {p.catalogue_tarifs && (
              <p className="text-[10px] text-white/55 mt-1 leading-snug line-clamp-2">{p.catalogue_tarifs}</p>
            )}
            <div className="flex items-center gap-2 mt-2">
              <a href={`${process.env.REACT_APP_BACKEND_URL}/api/admin/partners/${p.id}/doc/kbis`} target="_blank" rel="noreferrer"
                data-testid={`partner-doc-kbis-${p.id}`}
                className="inline-flex items-center gap-1 text-[10px] font-bold text-[#E9CF8E] hover:underline">
                <FileText size={11} /> Kbis
              </a>
              <a href={`${process.env.REACT_APP_BACKEND_URL}/api/admin/partners/${p.id}/doc/urssaf`} target="_blank" rel="noreferrer"
                data-testid={`partner-doc-urssaf-${p.id}`}
                className="inline-flex items-center gap-1 text-[10px] font-bold text-[#E9CF8E] hover:underline">
                <FileText size={11} /> URSSAF
              </a>
              {p.status === 'EN_VERIFICATION' && (
                <span className="flex gap-1.5 ml-auto">
                  <button type="button" onClick={() => act(p.id, 'validate')} disabled={busy !== null}
                    data-testid={`partner-validate-${p.id}`}
                    className="flex items-center gap-1 h-7 px-3 rounded-full text-[10px] font-bold text-[#1F0A33] bg-emerald-400 hover:brightness-110 disabled:opacity-50">
                    <Check size={11} /> Valider
                  </button>
                  <button type="button" onClick={() => act(p.id, 'reject')} disabled={busy !== null}
                    data-testid={`partner-reject-${p.id}`}
                    className="flex items-center gap-1 h-7 px-3 rounded-full text-[10px] font-bold text-red-200 border border-red-400/40 hover:bg-red-500/15 disabled:opacity-50">
                    <X size={11} /> Refuser
                  </button>
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
