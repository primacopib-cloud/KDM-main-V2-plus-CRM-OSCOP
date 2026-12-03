import { useEffect, useState } from 'react';
import { Clapperboard, Loader2, PlayCircle, Check, X, Coins } from 'lucide-react';
import { API, getAuthHeaders } from '../../services/http';

export const PopsSpotsAdminCard = () => {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(null);
  const [pricing, setPricing] = useState({ credits_per_unit: 30, unit_seconds: 30 });

  const load = () => {
    fetch(`${API}/admin/pops-spots`, { credentials: 'include', headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { setData(d); if (d?.pricing) setPricing(d.pricing); })
      .catch(() => {});
  };
  useEffect(load, []);

  const act = async (spotId, action) => {
    if (busy) return;
    setBusy(spotId + action);
    try {
      const r = await fetch(`${API}/admin/pops-spots/${spotId}/${action}`, {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: action === 'reject' ? JSON.stringify({ reason: 'Non conforme à la charte' }) : '{}',
      });
      if (r.ok) load();
    } catch { /* noop */ }
    setBusy(null);
  };

  const savePricing = async () => {
    setBusy('pricing');
    try {
      await fetch(`${API}/admin/pops-spot/pricing`, {
        method: 'PUT', credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
        body: JSON.stringify(pricing),
      });
    } catch { /* noop */ }
    setBusy(null);
  };

  const spots = data?.spots || [];
  const pending = spots.filter((s) => s.status === 'PENDING');

  return (
    <div data-testid="pops-spots-admin-card" className="rounded-2xl p-4 border border-white/10 bg-white/[0.03]">
      <div className="flex items-center gap-2 mb-1">
        <Clapperboard size={16} className="text-[#E9CF8E]" />
        <h3 className="text-sm font-bold text-white">Spots vidéo des boutiques POP'S</h3>
        {pending.length > 0 && (
          <span data-testid="pops-spots-pending-badge"
            className="px-2 py-0.5 rounded-full text-[9px] font-black bg-amber-500/25 text-amber-200 border border-amber-400/40">
            {pending.length} à valider
          </span>
        )}
      </div>
      <div className="flex items-end gap-2 mb-3 mt-2" data-testid="pops-pricing-form">
        <Coins size={14} className="text-[#D9B35A] mb-1.5" />
        <label className="text-[10px] text-white/55">
          Crédits
          <input type="number" min="1" value={pricing.credits_per_unit} data-testid="pops-pricing-credits"
            onChange={(e) => setPricing((p) => ({ ...p, credits_per_unit: Number(e.target.value) }))}
            className="ml-1 w-16 h-7 rounded-lg bg-white/10 border border-white/15 px-2 text-xs text-white" />
        </label>
        <span className="text-[10px] text-white/55 mb-1.5">par tranche de</span>
        <label className="text-[10px] text-white/55">
          Secondes
          <input type="number" min="5" value={pricing.unit_seconds} data-testid="pops-pricing-seconds"
            onChange={(e) => setPricing((p) => ({ ...p, unit_seconds: Number(e.target.value) }))}
            className="ml-1 w-16 h-7 rounded-lg bg-white/10 border border-white/15 px-2 text-xs text-white" />
        </label>
        <button type="button" onClick={savePricing} disabled={busy === 'pricing'} data-testid="pops-pricing-save"
          className="h-7 px-3 rounded-full text-[10px] font-bold on-gold text-[#2A1045] disabled:opacity-50"
          style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
          {busy === 'pricing' ? <Loader2 size={11} className="animate-spin" /> : 'Enregistrer le tarif'}
        </button>
      </div>
      {!data && <Loader2 size={14} className="animate-spin text-white/40" />}
      {data && spots.length === 0 && (
        <p className="text-[11px] text-white/40" data-testid="pops-spots-empty">Aucun spot détaillant pour l'instant.</p>
      )}
      <div className="space-y-2">
        {spots.map((s) => (
          <div key={s.id} data-testid={`pops-spot-row-${s.id}`}
            className="flex items-center gap-2 rounded-xl px-2.5 py-2 bg-white/[0.04] border border-white/10">
            <div className="flex-1 min-w-0">
              <p className="text-[11px] font-bold text-white/85 truncate">
                {s.detaillant?.company_name || s.detaillant?.email || 'Boutique'}
              </p>
              <p className="text-[9.5px] text-white/40">
                {(s.duration_ms / 1000).toFixed(0)} s — {s.credits_charged} crédits — {s.status}
              </p>
            </div>
            <a href={`${process.env.REACT_APP_BACKEND_URL}/api/admin/pops-spots/${s.id}/video`} target="_blank" rel="noreferrer"
              data-testid={`pops-spot-preview-${s.id}`} title="Prévisualiser la vidéo"
              className="p-1.5 rounded-lg text-white/50 hover:text-[#E9CF8E] hover:bg-white/10 transition-colors">
              <PlayCircle size={14} />
            </a>
            {s.status === 'PENDING' && (
              <>
                <button type="button" onClick={() => act(s.id, 'validate')} disabled={busy !== null}
                  data-testid={`pops-spot-validate-${s.id}`}
                  className="flex items-center gap-1 h-7 px-2.5 rounded-full text-[10px] font-bold text-[#1F0A33] bg-emerald-400 hover:brightness-110 disabled:opacity-50">
                  <Check size={11} /> Valider
                </button>
                <button type="button" onClick={() => act(s.id, 'reject')} disabled={busy !== null}
                  data-testid={`pops-spot-reject-${s.id}`}
                  className="flex items-center gap-1 h-7 px-2.5 rounded-full text-[10px] font-bold text-red-200 border border-red-400/40 hover:bg-red-500/15 disabled:opacity-50">
                  <X size={11} /> Refuser (rembourser)
                </button>
              </>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
