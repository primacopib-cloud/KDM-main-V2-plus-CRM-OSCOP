import { useEffect, useRef, useState } from 'react';
import { Clapperboard, Upload, Loader2, Coins, CheckCircle2, Clock3, XCircle } from 'lucide-react';
import { API, getAuthHeaders } from '../../services/http';

const STATUS = {
  PENDING: { label: 'En validation par O\'SCOP', icon: Clock3, cls: 'text-amber-300 border-amber-400/40 bg-amber-500/10' },
  ACTIVE: { label: 'Diffusé sur votre boutique', icon: CheckCircle2, cls: 'text-emerald-300 border-emerald-400/40 bg-emerald-500/10' },
  REJECTED: { label: 'Refusé (crédits remboursés)', icon: XCircle, cls: 'text-red-300 border-red-400/40 bg-red-500/10' },
};

export const PopsSpotCard = ({ onCreditsChanged }) => {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const fileRef = useRef(null);

  const load = () => {
    fetch(`${API}/pops-spot/status`, { credentials: 'include', headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then(setData)
      .catch(() => {});
  };
  useEffect(load, []);

  const upload = async (file) => {
    if (!file || busy) return;
    setError(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await fetch(`${API}/pops-spot/upload`, {
        method: 'POST', credentials: 'include', headers: getAuthHeaders(), body: fd,
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Téléversement impossible');
      load();
      onCreditsChanged?.();
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
    if (fileRef.current) fileRef.current.value = '';
  };

  if (!data) return null;
  const { pricing, credits, spot } = data;
  const st = spot ? STATUS[spot.status] : null;

  return (
    <div className="rounded-2xl border border-[#D9B35A]/30 bg-[#D9B35A]/[0.05] p-4" data-testid="pops-spot-card">
      <div className="flex items-center gap-2">
        <Clapperboard className="w-4 h-4 text-[#E9CF8E]" />
        <h3 className="text-sm font-bold text-[#E9CF8E]">Spot vidéo de ma boutique</h3>
      </div>
      <p className="text-[11px] text-white/55 mt-1 leading-snug">
        Une vidéo de présentation diffusée en haut de votre page boutique POP'S —
        {' '}<b className="text-white/80">{pricing.credits_per_unit} crédits par tranche de {pricing.unit_seconds} s</b>,
        validée par O'SCOP avant diffusion.
      </p>
      {error && <p data-testid="pops-spot-error" className="text-[11px] text-red-300 mt-2">⚠ {error}</p>}
      {spot && st && (
        <div className={`mt-2 flex items-center gap-2 rounded-xl border px-3 py-2 ${st.cls}`} data-testid="pops-spot-status">
          <st.icon className="w-4 h-4 shrink-0" />
          <div className="flex-1 min-w-0">
            <p className="text-[11px] font-bold">{st.label}</p>
            <p className="text-[9.5px] opacity-70 truncate">
              {(spot.duration_ms / 1000).toFixed(0)} s — {spot.credits_charged} crédits
              {spot.status === 'ACTIVE' ? ` — ${spot.views || 0} lecture${(spot.views || 0) > 1 ? 's' : ''}` : ''}
              {spot.status === 'REJECTED' && spot.reject_reason ? ` — ${spot.reject_reason}` : ''}
            </p>
          </div>
          {spot.url && (
            <a href={`${process.env.REACT_APP_BACKEND_URL}${spot.url}`} target="_blank" rel="noreferrer"
              data-testid="pops-spot-preview" className="text-[10px] font-bold underline">Voir</a>
          )}
        </div>
      )}
      <div className="mt-3 flex items-center gap-2">
        <input ref={fileRef} type="file" accept=".mp4,.webm,.mov" className="hidden"
          data-testid="pops-spot-file" onChange={(e) => upload(e.target.files?.[0])} />
        <button type="button" onClick={() => fileRef.current?.click()} disabled={busy}
          data-testid="pops-spot-upload"
          className="flex items-center gap-1.5 h-8 px-4 rounded-full text-xs font-bold on-gold text-[#2A1045] disabled:opacity-50"
          style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
          {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
          {spot ? 'Remplacer mon spot' : 'Téléverser mon spot'}
        </button>
        <span className="inline-flex items-center gap-1 text-[10px] text-white/50">
          <Coins className="w-3 h-3 text-[#D9B35A]" /> Solde : <b className="text-white/80">{credits}</b> crédits
        </span>
      </div>
    </div>
  );
};
