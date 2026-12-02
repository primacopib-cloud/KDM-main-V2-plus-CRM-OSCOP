import { useEffect, useState } from 'react';
import { ShieldCheck, Truck, Package, Gift, Store, Percent } from 'lucide-react';
import { API } from '../../services/http';

// Grille Coopérative DROM — Charte v3.3 : verrous, contributions, Lot de 3, cashback, packs.
const TIER_ROWS = [
  { label: 'Essentiel', threshold: '—', logistics: '5,5 %', cap: 'plafond 3 % (90 1ers jours)', cashback: '+4 %', color: '#9aa5b1' },
  { label: 'PRO / Grossiste DROM', threshold: '2 200 UCC ou 3 500 UCC/90 j', logistics: '3,5 %', cap: null, cashback: '+4 %', color: '#D9B35A' },
  { label: 'Ambassadeur / Flotte', threshold: '6 500 UCC ou 10 000 UCC/90 j', logistics: '2,5 %', cap: null, cashback: '+5 %', color: '#8CC63E' },
];
const B2C_ROWS = [
  { filiere: "NUMÉRI'SCOP / ADMINI'SCOP", rate: '1,25 %' },
  { filiere: "FORMA'SCOP", rate: '1,50 %' },
  { filiere: "AGRO'SCOP", rate: '1,75 %' },
  { filiere: "LOGI'SCOP", rate: '2,00 %' },
  { filiere: "BATI'SCOP / ÉNERGIE'SCOP", rate: '2,50 %' },
];

export const CharteGridCard = () => {
  const [packs, setPacks] = useState([]);
  useEffect(() => {
    fetch(`${API}/charte/packs`).then((r) => r.json()).then((d) => setPacks(d.packs || [])).catch(() => {});
  }, []);

  return (
    <div className="rounded-2xl border border-[#8CC63E]/30 bg-white/[0.04] p-5 space-y-5" data-testid="charte-grid-card">
      <div className="flex items-center gap-2">
        <ShieldCheck className="w-5 h-5 text-[#8CC63E]" />
        <div>
          <h3 className="text-sm font-bold text-white/90">Grille Coopérative DROM — Charte v3.3</h3>
          <p className="text-[11px] text-white/50">Verrous d'accès, contributions logistiques, Lot de 3, cashback COOP'ACT, packs NUMÉRI'SCOP.</p>
        </div>
      </div>

      {/* Verrous + contributions + cashback */}
      <div>
        <p className="text-[11px] font-bold text-[#E9CF8E] uppercase tracking-wide mb-2 flex items-center gap-1.5">
          <Truck className="w-3.5 h-3.5" /> Paliers d'accès & contributions logistiques
        </p>
        <div className="overflow-x-auto rounded-xl border border-white/10">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="bg-white/[0.05] text-white/60">
                <th className="text-left px-3 py-2 font-semibold">Palier</th>
                <th className="text-left px-3 py-2 font-semibold">Seuil d'accès</th>
                <th className="text-right px-3 py-2 font-semibold">Contribution logistique</th>
                <th className="text-right px-3 py-2 font-semibold">Cashback COOP'ACT</th>
              </tr>
            </thead>
            <tbody>
              {TIER_ROWS.map((t) => (
                <tr key={t.label} className="border-t border-white/[0.06]" data-testid={`charte-tier-${t.label.split(' ')[0].toLowerCase()}`}>
                  <td className="px-3 py-2 font-semibold" style={{ color: t.color }}>{t.label}</td>
                  <td className="px-3 py-2 text-white/70">{t.threshold}</td>
                  <td className="px-3 py-2 text-right text-white/80">{t.logistics}{t.cap && <span className="block text-[9px] text-white/40">{t.cap}</span>}</td>
                  <td className="px-3 py-2 text-right text-white/80">{t.cashback} UCC</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Lot de 3 */}
      <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3.5 flex items-start gap-3">
        <Package className="w-4 h-4 text-[#D9B35A] shrink-0 mt-0.5" />
        <div>
          <p className="text-[11px] font-bold text-white/85">Remise « Lot de 3 » — -8 %</p>
          <p className="text-[10.5px] text-white/55 mt-0.5">Appliquée automatiquement par lot complet de 3 unités, si la remise fournisseur du produit est ≥ 8 %.</p>
        </div>
      </div>

      {/* Taux cumulés B2C */}
      <div>
        <p className="text-[11px] font-bold text-[#E9CF8E] uppercase tracking-wide mb-2 flex items-center gap-1.5">
          <Percent className="w-3.5 h-3.5" /> Contribution solidaire B2C (mention « Prix TTC incluant… »)
        </p>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {B2C_ROWS.map((r) => (
            <div key={r.filiere} className="rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-2 text-center">
              <p className="text-[9.5px] text-white/50 leading-tight">{r.filiere}</p>
              <p className="text-[13px] font-bold text-[#E9CF8E] mt-0.5">{r.rate}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Packs NUMÉRI'SCOP */}
      <div>
        <p className="text-[11px] font-bold text-[#E9CF8E] uppercase tracking-wide mb-2 flex items-center gap-1.5">
          <Store className="w-3.5 h-3.5" /> Packs NUMÉRI'SCOP — Mise en Ligne & Catalogue Marchand
        </p>
        <div className="grid sm:grid-cols-3 gap-2.5">
          {packs.map((p) => (
            <div key={p.code} className="rounded-xl border border-white/10 bg-white/[0.04] p-3" data-testid={`charte-pack-${p.code}`}>
              <p className="text-[11px] font-bold text-white/85 leading-snug">{p.label}</p>
              <p className="text-[13px] font-bold text-[#E9CF8E] mt-1.5">{p.units} <span className="text-[10px] text-white/50">UCC</span></p>
            </div>
          ))}
        </div>
      </div>

      <p className="text-[10px] text-white/40 flex items-center gap-1.5">
        <Gift className="w-3 h-3" /> Unités de service internes (UCC), sans valeur monétaire ni reproductibilité — valeur contractuelle.
      </p>
    </div>
  );
};
