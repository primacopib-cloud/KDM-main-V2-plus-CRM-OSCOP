import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Building2, Upload, Loader2, CheckCircle2, ShieldCheck, ArrowLeft, Store, Gavel, Check, HelpCircle, Search } from 'lucide-react';
import { HoverCard, HoverCardTrigger, HoverCardContent } from '../components/ui/hover-card';

const API = process.env.REACT_APP_BACKEND_URL;
const FILIERES = ['Alimentaire & épicerie', 'Fruits & légumes', 'Boissons', 'Hygiène & entretien',
  'Artisanat & fabrication locale', 'Services', 'Autre'];
const TYPES = [
  {
    value: 'FOURNISSEUR_LOLODRIVE_PRO', label: 'Fournisseur LOLODRIVE Pro', icon: Store,
    desc: 'Vendez vos produits aux particuliers via les drives et magasins LOLODRIVE.',
    accent: '#8CC63E',
  },
  {
    value: 'REPONDEUR_COOPACT', label: "Répondeur COOP'ACT", icon: Gavel,
    desc: "Répondez aux appels d'offres des acheteurs professionnels en salle COOP'ACT.",
    accent: '#D9B35A',
  },
];

export default function PartnerApplyPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ siret: '', raison_sociale: '', filiere: FILIERES[0], email: '', telephone: '', type_partenariat: TYPES[0].value, catalogue: '' });
  const [files, setFiles] = useState({ kbis: null, urssaf: null });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const [showTrack, setShowTrack] = useState(false);
  const [track, setTrack] = useState({ ref: '', email: '' });
  const [trackBusy, setTrackBusy] = useState(false);
  const [trackResult, setTrackResult] = useState(null);
  const [trackError, setTrackError] = useState(null);

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const siretClean = form.siret.replace(/\s/g, '');
  const siretOk = /^\d{14}$/.test(siretClean);

  const lookup = async (e) => {
    e.preventDefault();
    if (trackBusy) return;
    setTrackError(null); setTrackResult(null); setTrackBusy(true);
    try {
      const q = new URLSearchParams({ ref: track.ref.trim(), email: track.email.trim() });
      const r = await fetch(`${API}/api/partners/track?${q}`);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Recherche impossible — réessayez.');
      setTrackResult(d);
    } catch (err) {
      setTrackError(err.message);
    }
    setTrackBusy(false);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError(null);
    if (!siretOk) { setError('SIRET invalide — 14 chiffres sans espaces.'); return; }
    if (!files.kbis || !files.urssaf) { setError('Kbis et attestation URSSAF sont obligatoires.'); return; }
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('siret', siretClean);
      fd.append('raison_sociale', form.raison_sociale);
      fd.append('filiere', form.filiere);
      fd.append('catalogue', form.catalogue);
      fd.append('email', form.email.trim());
      fd.append('telephone', form.telephone.trim());
      fd.append('type_partenariat', form.type_partenariat);
      fd.append('kbis', files.kbis);
      fd.append('urssaf', files.urssaf);
      const r = await fetch(`${API}/api/partners/apply`, { method: 'POST', body: fd });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || 'Envoi impossible — réessayez.');
      setDone(d);
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };

  const inputCls = 'w-full h-11 rounded-xl bg-white/10 border border-white/15 px-3 text-sm text-white placeholder-white/30 focus:border-[#D9B35A] focus:outline-none';

  return (
    <div data-testid="partner-apply-page" className="min-h-screen py-10 px-4 text-white"
      style={{ background: 'linear-gradient(180deg, #1F0A33 0%, #2A1045 55%, #1F0A33 100%)' }}>
      <div className="max-w-xl mx-auto">
        <button type="button" onClick={() => navigate('/')} data-testid="partner-back"
          className="flex items-center gap-1.5 text-xs text-white/50 hover:text-white mb-6 transition-colors">
          <ArrowLeft size={14} /> Retour à l'accueil
        </button>
        {!done ? (
          <>
            <div className="text-center mb-6">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-black uppercase tracking-wider text-[#2A1045]"
                style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
                <Building2 size={11} /> Portail Partenaires
              </span>
              <h1 className="text-2xl font-black mt-3" style={{ color: '#E9CF8E' }}>Devenir partenaire fournisseur</h1>
              <p className="text-xs text-white/60 mt-2 leading-relaxed">
                Rejoignez la centrale KDMARCHÉ × O'SCOP. Votre dossier passe par une
                <b> vérification obligatoire</b> avant toute mise en ligne d'offre.
              </p>
            </div>
            <form onSubmit={submit} className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <div>
                <label className="text-[11px] font-bold text-white/70 block mb-1">SIRET (14 chiffres) *</label>
                <input value={form.siret} onChange={(e) => set('siret', e.target.value.replace(/[^\d\s]/g, '').slice(0, 17))}
                  data-testid="partner-siret" placeholder="903 459 139 00012" className={inputCls} required />
                {form.siret && !siretOk && <p className="text-[10px] text-amber-300 mt-1">14 chiffres attendus</p>}
              </div>
              <div>
                <label className="text-[11px] font-bold text-white/70 block mb-1">Raison sociale *</label>
                <input value={form.raison_sociale} onChange={(e) => set('raison_sociale', e.target.value)}
                  data-testid="partner-raison" placeholder="SARL Ti Fournil" className={inputCls} required />
              </div>
              <div>
                <label className="text-[11px] font-bold text-white/70 block mb-1">Filière d'activité *</label>
                <select value={form.filiere} onChange={(e) => set('filiere', e.target.value)}
                  data-testid="partner-filiere" className={`${inputCls} [color-scheme:dark]`}>
                  {FILIERES.map((f) => <option key={f} value={f}>{f}</option>)}
                </select>
              </div>
              <div>
                <div className="flex items-center gap-1.5 mb-1.5">
                  <label className="text-[11px] font-bold text-white/70">Type de partenariat *</label>
                  <HoverCard openDelay={150} closeDelay={100}>
                    <HoverCardTrigger asChild>
                      <button type="button" data-testid="partner-type-help" aria-label="Quel type choisir ?"
                        className="inline-flex items-center gap-1 text-[10px] font-semibold text-[#E9CF8E]/90 hover:text-[#E9CF8E] underline decoration-dotted underline-offset-2 transition-colors">
                        <HelpCircle size={12} /> Quel type choisir ?
                      </button>
                    </HoverCardTrigger>
                    <HoverCardContent side="bottom" align="start"
                      className="w-[320px] rounded-2xl border border-[#D9B35A]/30 bg-[#241040] p-4 text-white shadow-2xl z-[70]"
                      data-testid="partner-type-help-card">
                      <p className="text-[11px] font-bold text-[#E9CF8E] mb-2">Choisissez selon votre client :</p>
                      <div className="space-y-2.5 text-[10.5px] leading-snug">
                        <div className="flex gap-2">
                          <Store size={14} className="shrink-0 mt-0.5" style={{ color: '#8CC63E' }} />
                          <p><b className="text-white/90">Fournisseur LOLODRIVE Pro</b> — vous vendez aux <b>particuliers</b> : vos produits sont distribués dans les drives et magasins LOLODRIVE.</p>
                        </div>
                        <div className="flex gap-2">
                          <Gavel size={14} className="shrink-0 mt-0.5" style={{ color: '#D9B35A' }} />
                          <p><b className="text-white/90">Répondeur COOP'ACT</b> — vous vendez aux <b>professionnels</b> : vous répondez aux appels d'offres (enchères inversées) des acheteurs en salle COOP'ACT.</p>
                        </div>
                        <p className="text-white/50 pt-1 border-t border-white/10">Dans le doute, choisissez LOLODRIVE Pro : notre équipe pourra ajuster votre profil lors de la validation.</p>
                      </div>
                    </HoverCardContent>
                  </HoverCard>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3" role="radiogroup" aria-label="Type de partenariat">
                  {TYPES.map((t) => {
                    const active = form.type_partenariat === t.value;
                    const Icon = t.icon;
                    return (
                      <button key={t.value} type="button" role="radio" aria-checked={active}
                        onClick={() => set('type_partenariat', t.value)}
                        data-testid={`partner-type-${t.value === 'FOURNISSEUR_LOLODRIVE_PRO' ? 'lolodrive' : 'coopact'}`}
                        className={`relative text-left rounded-2xl border-2 p-4 transition-all duration-200 ${
                          active
                            ? 'border-[#D9B35A] bg-[#D9B35A]/[0.08] shadow-[0_0_0_1px_#D9B35A]'
                            : 'border-white/12 bg-white/[0.03] hover:border-white/30 hover:bg-white/[0.05]'
                        }`}>
                        {active && (
                          <span className="absolute top-2.5 right-2.5 w-5 h-5 rounded-full bg-[#D9B35A] flex items-center justify-center">
                            <Check size={12} className="text-[#2A1045]" strokeWidth={3.5} />
                          </span>
                        )}
                        <span className="inline-flex items-center justify-center w-9 h-9 rounded-xl mb-2"
                          style={{ background: `${t.accent}22`, color: t.accent }}>
                          <Icon size={18} />
                        </span>
                        <p className={`text-[12.5px] font-bold leading-snug ${active ? 'text-[#E9CF8E]' : 'text-white/85'}`}>{t.label}</p>
                        <p className="text-[10px] text-white/50 leading-snug mt-1">{t.desc}</p>
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="text-[11px] font-bold text-white/70 block mb-1">Email de contact *</label>
                  <input type="email" value={form.email} onChange={(e) => set('email', e.target.value)}
                    data-testid="partner-email" placeholder="contact@votre-entreprise.com" className={inputCls} required />
                </div>
                <div>
                  <label className="text-[11px] font-bold text-white/70 block mb-1">Téléphone *</label>
                  <input type="tel" value={form.telephone} onChange={(e) => set('telephone', e.target.value)}
                    data-testid="partner-telephone" placeholder="+590 690 00 00 00" className={inputCls} required />
                </div>
              </div>
              <p className="text-[10px] text-white/40 -mt-2">Accusé de réception puis réponse de validation envoyés à l'email de contact.</p>
              <div>
                <label className="text-[11px] font-bold text-white/70 block mb-1">Catalogue / tarifs (présentation)</label>
                <textarea value={form.catalogue} onChange={(e) => set('catalogue', e.target.value)}
                  data-testid="partner-catalogue" rows={3}
                  placeholder="Gammes proposées, conditionnements, tarifs indicatifs…"
                  className="w-full rounded-xl bg-white/10 border border-white/15 px-3 py-2 text-sm text-white placeholder-white/30 focus:border-[#D9B35A] focus:outline-none" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                {[['kbis', 'Kbis (PDF/image) *'], ['urssaf', 'Attestation URSSAF *']].map(([k, label]) => (
                  <label key={k} className="rounded-xl border border-dashed border-white/20 bg-white/[0.03] p-3 text-center cursor-pointer hover:border-[#D9B35A]/50 transition-colors block"
                    data-testid={`partner-doc-${k}`}>
                    <Upload size={16} className="mx-auto mb-1 text-[#D9B35A]" />
                    <span className="text-[10px] font-bold text-white/70 block">{label}</span>
                    <span className="text-[9px] text-white/40 block truncate mt-0.5">
                      {files[k] ? files[k].name : 'Choisir un fichier (max 10 Mo)'}
                    </span>
                    <input type="file" accept=".pdf,.jpg,.jpeg,.png" className="hidden"
                      data-testid={`partner-file-${k}`}
                      onChange={(e) => setFiles((f) => ({ ...f, [k]: e.target.files?.[0] || null }))} />
                  </label>
                ))}
              </div>
              {error && <p data-testid="partner-error" className="text-[11px] text-red-300">⚠ {error}</p>}
              <button type="submit" disabled={busy} data-testid="partner-submit"
                className="w-full h-11 rounded-full text-sm font-black on-gold text-[#2A1045] disabled:opacity-50 flex items-center justify-center gap-2"
                style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
                {busy ? <Loader2 size={15} className="animate-spin" /> : <ShieldCheck size={15} />}
                Soumettre ma candidature
              </button>
              <p className="text-[9.5px] text-white/40 text-center leading-snug">
                Vos documents restent confidentiels et ne servent qu'à la vérification du dossier.
              </p>
            </form>

            {/* Suivi de dossier */}
            <div className="mt-6 text-center">
              <button type="button" onClick={() => setShowTrack((s) => !s)} data-testid="partner-track-toggle"
                className="text-[11px] font-semibold text-[#E9CF8E]/90 hover:text-[#E9CF8E] underline decoration-dotted underline-offset-2 transition-colors">
                {showTrack ? 'Masquer le suivi' : 'Déjà candidat ? Suivre mon dossier'}
              </button>
              {showTrack && (
                <form onSubmit={lookup} className="mt-3 rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-left" data-testid="partner-track-form">
                  <p className="text-[11px] font-bold text-white/80 mb-2.5 flex items-center gap-1.5">
                    <Search size={13} className="text-[#D9B35A]" /> Suivi de votre candidature
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <input value={track.ref} onChange={(e) => setTrack((t) => ({ ...t, ref: e.target.value }))}
                      data-testid="partner-track-ref" placeholder="Référence OSC-PART-…" className={inputCls} required />
                    <input type="email" value={track.email} onChange={(e) => setTrack((t) => ({ ...t, email: e.target.value }))}
                      data-testid="partner-track-email" placeholder="Email de contact" className={inputCls} required />
                  </div>
                  <button type="submit" disabled={trackBusy} data-testid="partner-track-submit"
                    className="mt-3 w-full h-10 rounded-full text-xs font-black on-gold text-[#2A1045] disabled:opacity-50 flex items-center justify-center gap-2"
                    style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
                    {trackBusy ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />}
                    Consulter le statut
                  </button>
                  {trackError && <p data-testid="partner-track-error" className="text-[10.5px] text-red-300 mt-2">⚠ {trackError}</p>}
                  {trackResult && (
                    <div className="mt-3 rounded-xl border border-white/10 bg-white/[0.04] p-3" data-testid="partner-track-result">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[12px] font-bold text-white/90">{trackResult.raison_sociale}</p>
                        <span className={`px-2 py-0.5 rounded-full text-[9px] font-black ${
                          trackResult.status === 'VALIDE' ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-400/40'
                          : trackResult.status === 'REFUSE' ? 'bg-red-500/15 text-red-300 border border-red-400/40'
                          : 'bg-amber-500/15 text-amber-300 border border-amber-400/40'}`} data-testid="partner-track-status">
                          {trackResult.status_label}
                        </span>
                      </div>
                      <p className="text-[10px] text-white/55 mt-1.5 leading-snug">{trackResult.hint}</p>
                      <p className="text-[9px] text-white/35 mt-2">
                        {trackResult.ref}{trackResult.type_partenariat ? ` · ${trackResult.type_partenariat}` : ''} · déposé le {trackResult.created_at ? new Date(trackResult.created_at).toLocaleDateString('fr-FR') : '—'}
                      </p>
                    </div>
                  )}
                </form>
              )}
            </div>
          </>
        ) : (
          <div className="rounded-2xl border border-emerald-400/30 bg-emerald-500/10 p-6 text-center" data-testid="partner-success">
            <CheckCircle2 size={36} className="mx-auto text-emerald-300 mb-3" />
            <h2 className="text-lg font-black text-emerald-200">Dossier {done.ref} reçu !</h2>
            <p className="text-xs text-white/70 mt-2 leading-relaxed">{done.message}</p>
            <p className="text-[10px] text-white/45 mt-3">Référence CMC : siret-{siretClean} — statut PARTENAIRE_EXTERNE</p>
            <button type="button"
              onClick={() => { setDone(null); setTrack({ ref: done.ref, email: form.email.trim() }); setShowTrack(true); setTimeout(() => document.querySelector('[data-testid="partner-track-submit"]')?.click(), 120); }}
              data-testid="partner-done-track"
              className="mt-4 inline-flex items-center gap-1.5 h-9 px-4 rounded-full text-xs font-bold on-gold text-[#2A1045]"
              style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
              <Search size={13} /> Suivre mon dossier
            </button>
            <button type="button" onClick={() => navigate('/')} data-testid="partner-done-home"
              className="mt-5 px-6 h-10 rounded-full text-xs font-bold on-gold text-[#2A1045]"
              style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
              Retour à l'accueil
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
