import { useEffect, useRef, useState } from 'react';
import { Clapperboard, Upload, RotateCcw, Loader2, PlayCircle } from 'lucide-react';
import { API, getAuthHeaders } from '../../services/http';

const SLOT_ICONS = { main: '🎬', story: '📱', offre: '🏷️', offre_story: '📲' };

export const SpotsCard = () => {
  const [slots, setSlots] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const fileRef = useRef({});

  const load = () => {
    fetch(`${API}/spots/config`, { credentials: 'include', headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setSlots(d?.slots || {}))
      .catch(() => setSlots({}));
  };
  useEffect(load, []);

  const upload = async (slot, file) => {
    if (!file || busy) return;
    setError(null);
    setBusy(slot);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await fetch(`${API}/admin/spots/${slot}`, {
        method: 'POST', credentials: 'include', headers: getAuthHeaders(), body: fd,
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Téléversement impossible');
      load();
    } catch (e) {
      setError(e.message);
    }
    setBusy(null);
    if (fileRef.current[slot]) fileRef.current[slot].value = '';
  };

  const reset = async (slot) => {
    if (busy) return;
    setBusy(slot);
    try {
      await fetch(`${API}/admin/spots/${slot}`, {
        method: 'DELETE', credentials: 'include', headers: getAuthHeaders(),
      });
      load();
    } catch { /* noop */ }
    setBusy(null);
  };

  return (
    <div data-testid="spots-card" className="rounded-2xl p-4 border border-white/10 bg-white/[0.03]">
      <div className="flex items-center gap-2 mb-1">
        <Clapperboard size={16} className="text-[#E9CF8E]" />
        <h3 className="text-sm font-bold text-white">Spots vidéo LOLODRIVE</h3>
      </div>
      <p className="text-[11px] text-white/50 mb-3 leading-snug">
        Remplacez chaque spot par simple téléversement (MP4, max 60 Mo). La durée est détectée automatiquement.
      </p>
      {error && <p data-testid="spots-error" className="text-[11px] text-red-300 mb-2">⚠ {error}</p>}
      {!slots && <Loader2 size={14} className="animate-spin text-white/40" />}
      <div className="space-y-2">
        {slots && Object.entries(slots).map(([slot, s]) => (
          <div key={slot} data-testid={`spot-slot-${slot}`}
            className="flex items-center gap-2 rounded-xl px-2.5 py-2 bg-white/[0.04] border border-white/10">
            <span className="text-base">{SLOT_ICONS[slot]}</span>
            <div className="flex-1 min-w-0">
              <p className="text-[11px] font-bold text-white/85 truncate">{s.label}</p>
              <p className="text-[9.5px] text-white/40 truncate">
                {(s.duration_ms / 1000).toFixed(1)} s — {s.custom ? `personnalisé (${s.updated_by || 'admin'})` : 'version standard'}
              </p>
            </div>
            <a href={`${process.env.REACT_APP_BACKEND_URL}${s.url}`} target="_blank" rel="noreferrer"
              data-testid={`spot-preview-${slot}`} title="Voir la vidéo actuelle"
              className="p-1.5 rounded-lg text-white/50 hover:text-[#E9CF8E] hover:bg-white/10 transition-colors">
              <PlayCircle size={14} />
            </a>
            <input ref={(el) => { fileRef.current[slot] = el; }} type="file" accept=".mp4,.webm,.mov" className="hidden"
              data-testid={`spot-file-${slot}`} onChange={(e) => upload(slot, e.target.files?.[0])} />
            <button type="button" onClick={() => fileRef.current[slot]?.click()} disabled={busy !== null}
              data-testid={`spot-upload-${slot}`}
              className="flex items-center gap-1 h-7 px-2.5 rounded-full text-[10px] font-bold on-gold text-[#2A1045] disabled:opacity-50"
              style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
              {busy === slot ? <Loader2 size={11} className="animate-spin" /> : <Upload size={11} />} Remplacer
            </button>
            {s.custom && (
              <button type="button" onClick={() => reset(slot)} disabled={busy !== null}
                data-testid={`spot-reset-${slot}`} title="Revenir à la version standard"
                className="p-1.5 rounded-lg text-white/40 hover:text-red-300 hover:bg-white/10 transition-colors disabled:opacity-50">
                <RotateCcw size={13} />
              </button>
            )}
            {s.custom && (
              <span className="flex items-center gap-1" data-testid={`spot-window-${slot}`}>
                <input type="datetime-local" defaultValue={(s.starts_at || '').slice(0, 16)}
                  data-testid={`spot-window-start-${slot}`} title="Début de diffusion (vide = dès maintenant)"
                  className="h-7 w-[8.7rem] rounded-lg bg-white/10 border border-white/15 px-1.5 text-[9px] text-white [color-scheme:dark]" />
                <input type="datetime-local" defaultValue={(s.ends_at || '').slice(0, 16)}
                  data-testid={`spot-window-end-${slot}`} title="Fin de diffusion (vide = permanente)"
                  className="h-7 w-[8.7rem] rounded-lg bg-white/10 border border-white/15 px-1.5 text-[9px] text-white [color-scheme:dark]" />
                <button type="button" disabled={busy !== null} data-testid={`spot-window-save-${slot}`}
                  title="Programmer la diffusion"
                  onClick={async (e) => {
                    const box = e.currentTarget.parentElement;
                    const [st, en] = box.querySelectorAll('input');
                    setBusy(slot);
                    try {
                      await fetch(`${API}/admin/spots/${slot}/window`, {
                        method: 'PUT', credentials: 'include',
                        headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
                        body: JSON.stringify({
                          starts_at: st.value ? new Date(st.value).toISOString() : null,
                          ends_at: en.value ? new Date(en.value).toISOString() : null,
                        }),
                      });
                      load();
                    } catch { /* noop */ }
                    setBusy(null);
                  }}
                  className="h-7 px-2 rounded-full text-[9px] font-bold on-gold text-[#2A1045] disabled:opacity-50"
                  style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
                  📅
                </button>
                {s.scheduled && <span className="text-[8.5px] text-sky-300">programmé</span>}
              </span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
