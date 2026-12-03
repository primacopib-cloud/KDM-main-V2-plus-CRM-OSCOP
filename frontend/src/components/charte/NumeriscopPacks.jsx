import { useEffect, useState } from 'react';
import { Store, Loader2, CheckCircle2, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { API, getAuthHeaders } from '../../services/http';

const authH = () => ({ ...getAuthHeaders(), 'Content-Type': 'application/json' });

// Packs NUMÉRI'SCOP « Mise en Ligne & Catalogue Marchand » (150–350 UCC) — Charte v3.3 DROM.
export const NumeriscopPacks = () => {
  const [packs, setPacks] = useState(null);
  const [wallet, setWallet] = useState(null);
  const [owned, setOwned] = useState([]);
  const [busy, setBusy] = useState(null);

  const load = () => {
    fetch(`${API}/charte/packs`).then((r) => r.json()).then((d) => setPacks(d.packs)).catch(() => setPacks([]));
    fetch(`${API}/charte/my-tier`, { headers: getAuthHeaders() }).then((r) => (r.ok ? r.json() : null)).then(setWallet).catch(() => {});
    fetch(`${API}/charte/my-packs`, { headers: getAuthHeaders() }).then((r) => (r.ok ? r.json() : null)).then((d) => setOwned((d && d.orders) || [])).catch(() => {});
  };
  useEffect(load, []);

  const buy = async (code) => {
    if (busy) return;
    setBusy(code);
    try {
      const r = await fetch(`${API}/charte/packs/${code}/purchase`, { method: 'POST', headers: authH() });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Achat impossible');
      toast.success(d.message || 'Pack activé');
      load();
    } catch (e) {
      toast.error(e.message);
    }
    setBusy(null);
  };

  if (!packs || packs.length === 0) return null;
  const balance = wallet?.balance_ucc ?? 0;
  const ownedCodes = new Set(owned.map((o) => o.pack_code));

  return (
    <div className="rounded-2xl border border-[#8CC63E]/30 bg-white/[0.04] p-5" data-testid="numeriscop-packs">
      <div className="flex items-center justify-between flex-wrap gap-2 mb-1">
        <p className="text-sm font-bold flex items-center gap-2">
          <Store className="w-4 h-4 text-[#8CC63E]" /> Packs NUMÉRI'SCOP — Mise en Ligne & Catalogue Marchand
        </p>
        <span className="text-[11px] font-semibold text-[#E9CF8E]" data-testid="numeriscop-balance">
          Solde : {balance} UCC
        </span>
      </div>
      {wallet && (
        <div className="mb-3 flex items-center gap-2" data-testid="societaire-badge-row">
          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
            wallet.is_societaire
              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-400/40'
              : 'bg-amber-500/15 text-amber-300 border-amber-400/40'}`} data-testid="societaire-badge">
            {wallet.is_societaire ? `Sociétaire ${wallet.societaire_status}` : 'Partenaire externe'}
          </span>
          {wallet.college && <span className="text-[10px] text-white/50">Collège : {wallet.college}</span>}
        </div>
      )}
      <p className="text-xs text-white/55 mb-4">Accompagnement à la création de votre boutique sur LOLODRIVE Pro. Paiement en UCC (unités de service internes, sans valeur monétaire).</p>
      <div className="grid sm:grid-cols-3 gap-3">
        {packs.map((p) => {
          const isOwned = ownedCodes.has(p.code);
          const canAfford = balance >= p.units;
          return (
            <div key={p.code} className="rounded-xl border border-white/12 bg-white/[0.04] p-4 flex flex-col"
              data-testid={`numeriscop-pack-${p.code}`}>
              <p className="text-[13px] font-bold text-white/90 leading-snug">{p.label}</p>
              <p className="text-[10.5px] text-white/50 mt-1.5 leading-snug flex-1">{p.desc}</p>
              <p className="text-xl font-bold text-[#E9CF8E] mt-2">{p.units} <span className="text-xs text-white/60">UCC</span></p>
              <button type="button" disabled={busy === p.code || isOwned}
                onClick={() => buy(p.code)} data-testid={`numeriscop-buy-${p.code}`}
                className={`mt-3 h-9 rounded-full text-xs font-black flex items-center justify-center gap-1.5 disabled:opacity-60 ${
                  isOwned ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-400/40'
                  : canAfford ? 'text-[#2A1045]' : 'bg-white/10 text-white/40 cursor-not-allowed'}`}
                style={!isOwned && canAfford ? { background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' } : undefined}>
                {busy === p.code ? <Loader2 size={13} className="animate-spin" />
                  : isOwned ? <><CheckCircle2 size={13} /> Activé</>
                  : canAfford ? <><Sparkles size={13} /> Activer ce pack</>
                  : 'Solde insuffisant'}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
