import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Store, Coins, Package, BadgeCheck, ArrowLeft, Eye } from 'lucide-react';
import { toast } from 'sonner';
import { detaillantAPI } from '../services/api.detaillant';
import { authAPI } from '../services/api';
import { DetaillantProfileCard } from '../components/detaillant/DetaillantProfileCard';
import { DetaillantOfferForm } from '../components/detaillant/DetaillantOfferForm';
import { DetaillantSalesTable } from '../components/detaillant/DetaillantSalesTable';
import { DetaillantReviewsCard } from '../components/detaillant/DetaillantReviewsCard';
import { DetaillantFollowersCard } from '../components/detaillant/DetaillantFollowersCard';
import { DetaillantWeeklyRecapsCard } from '../components/detaillant/DetaillantWeeklyRecapsCard';
import { DetaillantConventionCard, downloadAuthedPdf } from '../components/detaillant/DetaillantConventionCard';
import { PopsSpotCard } from '../components/detaillant/PopsSpotCard';
import { ShopViewsChart } from '../components/detaillant/ShopViewsChart';
import { NumeriscopPacks } from '../components/charte/NumeriscopPacks';
import { CessionFicheModal } from '../components/detaillant/CessionFicheModal';
import { DT } from '../components/detaillant/detaillantI18n';

const STATUS_COLOR = { PENDING: '#f59e0b', APPROVED: '#10b981', REJECTED: '#ef4444' };

export default function DetaillantSpacePage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [lang, setLang] = useState('fr');
  const t = DT[lang];
  const [info, setInfo] = useState(null);
  const [offers, setOffers] = useState([]);
  const [reg, setReg] = useState({ email: '', password: '', company_name: '' });
  const [guest, setGuest] = useState(false);
  const [conventionSigned, setConventionSigned] = useState(true);
  const [cessionOffer, setCessionOffer] = useState(null);

  const load = useCallback(async () => {
    try {
      const [i, o] = await Promise.all([detaillantAPI.profile(), detaillantAPI.myOffers()]);
      setInfo(i); setOffers(o.offers || []); setGuest(false);
    } catch {
      setGuest(true);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const sid = params.get('sub_session');
    if (sid) {
      detaillantAPI.activate(sid)
        .then(() => { toast.success('Abonnement Détaillant activé ✓'); load(); })
        .catch((e) => toast.error(e.message));
    }
    const cid = params.get('credits_session');
    if (cid) {
      detaillantAPI.creditsActivate(cid)
        .then((r) => { toast.success(`+${r.credits} crédits COOP'ACT crédités ✓`); load(); })
        .catch((e) => toast.error(e.message));
    }
  }, [params, load]);

  const buyCredits = async (pack) => {
    try {
      const r = await detaillantAPI.creditsCheckout(pack, window.location.origin);
      window.location.href = r.checkout_url;
    } catch (e) { toast.error(e.message); }
  };

  const register = async () => {
    try {
      await detaillantAPI.register(reg);
      await authAPI.login(reg.email, reg.password);
      toast.success('Compte Détaillant créé ✓');
      await load();
    } catch (e) { toast.error(e.message); }
  };

  const subscribe = async () => {
    try {
      const r = await detaillantAPI.checkout(window.location.origin);
      window.location.href = r.checkout_url;
    } catch (e) { toast.error(e.message); }
  };

  const langBtns = (
    <div className="flex gap-1" data-testid="dt-lang-switch">
      {['fr', 'en', 'es', 'gcf', 'ar'].map((l) => (
        <button key={l} onClick={() => setLang(l)} data-testid={`dt-lang-${l}`}
          className={`px-2 h-7 rounded-full text-[10px] font-bold border ${lang === l ? 'bg-[#D9B35A] text-black border-[#D9B35A]' : 'text-white/60 border-white/15 hover:border-[#D9B35A]/50'}`}>
          {l === 'ar' ? 'ع' : l.toUpperCase()}
        </button>
      ))}
    </div>
  );

  if (guest) {
    return (
      <div className="min-h-screen bg-[#0a0a0f] text-white px-4 py-10">
        <div className="max-w-md mx-auto space-y-4" data-testid="detaillant-register">
          <div className="flex items-center justify-between">
            <h1 className="text-2xl font-bold text-[#E9CF8E]">{t.space}</h1>
            {langBtns}
          </div>
          <p className="text-sm text-white/60">{t.tagline}. {t.subNeeded}</p>
          <input placeholder={t.company} value={reg.company_name}
            onChange={(e) => setReg((p) => ({ ...p, company_name: e.target.value }))}
            className="w-full h-10 px-3 rounded-lg bg-white/[0.05] border border-white/15 text-sm" data-testid="reg-company" />
          <input placeholder={t.email} type="email" value={reg.email}
            onChange={(e) => setReg((p) => ({ ...p, email: e.target.value }))}
            className="w-full h-10 px-3 rounded-lg bg-white/[0.05] border border-white/15 text-sm" data-testid="reg-email" />
          <input placeholder={t.password} type="password" value={reg.password}
            onChange={(e) => setReg((p) => ({ ...p, password: e.target.value }))}
            className="w-full h-10 px-3 rounded-lg bg-white/[0.05] border border-white/15 text-sm" data-testid="reg-password" />
          <button onClick={register} data-testid="reg-submit"
            className="w-full h-10 rounded-full bg-[#D9B35A] text-black text-sm font-bold hover:bg-[#E9CF8E]">
            {t.register}
          </button>
          <button onClick={() => navigate('/connexion')} className="w-full text-xs text-white/50 hover:text-white underline">
            {t.login}
          </button>
        </div>
      </div>
    );
  }

  if (!info) return <div className="min-h-screen bg-[#0a0a0f]" />;

  return (
    <div className="min-h-screen bg-[#0a0a0f] text-white px-4 py-8">
      <div className="max-w-4xl mx-auto space-y-5" data-testid="detaillant-space">
        <button type="button" onClick={() => (window.history.length > 1 ? navigate(-1) : navigate('/detaillant'))}
          data-testid="dt-back-btn"
          className="inline-flex items-center gap-1.5 h-8 px-3 rounded-full border border-white/20 text-xs font-semibold text-white/70 hover:text-white hover:bg-white/5 transition-colors">
          <ArrowLeft className="w-3.5 h-3.5" /> Retour
        </button>
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <h1 className="text-2xl font-bold text-[#E9CF8E] flex items-center gap-2">
              <Store className="w-6 h-6" /> {t.space}
            </h1>
            <p className="text-xs text-white/50 mt-1">{t.tagline}</p>
          </div>
          {langBtns}
        </div>

        <PopsSpotCard onCreditsChanged={load} />
        <ShopViewsChart />
        <NumeriscopPacks />

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3" data-testid="dt-kpi-credits">
            <Coins className="w-4 h-4 text-[#D9B35A]" />
            <p className="text-lg font-bold mt-1">{info.credits}</p>
            <p className="text-[10px] text-white/50">{t.credits}</p>
            <div className="flex gap-1 mt-1.5 flex-wrap">
              {[['P100', '100'], ['P300', '300'], ['P500', '500']].map(([pack, n]) => (
                <button key={pack} onClick={() => buyCredits(pack)} data-testid={`dt-buy-${pack}`}
                  className="px-1.5 h-5 rounded-full text-[9px] font-bold text-[#E9CF8E] border border-[#D9B35A]/40 hover:bg-[#D9B35A]/15">
                  +{n} ({n / 10} €)
                </button>
              ))}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3" data-testid="dt-kpi-views">
            <Eye className="w-4 h-4 text-[#D9B35A]" />
            <p className="text-lg font-bold mt-1">{info.page_views || 0}</p>
            <p className="text-[10px] text-white/50">Visites de votre vitrine</p>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3" data-testid="dt-kpi-offers">
            <Package className="w-4 h-4 text-[#D9B35A]" />
            <p className="text-lg font-bold mt-1">{info.offers_used_this_month}/{info.included_offers}</p>
            <p className="text-[10px] text-white/50">{t.offersUsed}</p>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3" data-testid="dt-kpi-sub">
            <BadgeCheck className={`w-4 h-4 ${info.subscription_active ? 'text-emerald-400' : 'text-white/30'}`} />
            <p className="text-xs font-bold mt-1">{info.subscription_active ? t.subActive : '—'}</p>
            <p className="text-[10px] text-white/50">390 €/mois</p>
          </div>
        </div>

        {info.subscription_active && (() => {
          const until = info.subscription?.valid_until;
          if (!until) return null;
          const daysLeft = Math.ceil((new Date(until) - Date.now()) / 86400000);
          if (daysLeft > 7 || daysLeft < 0) return null;
          return (
            <div className="rounded-2xl border border-orange-400/40 bg-orange-500/[0.08] p-3 flex flex-wrap items-center justify-between gap-2"
              data-testid="dt-expiry-banner">
              <p className="text-xs font-bold text-orange-200">
                ⏳ Votre abonnement POP'S expire {daysLeft === 0 ? "aujourd'hui" : daysLeft === 1 ? 'demain' : `dans ${daysLeft} jours`}
                {' '}({new Date(until).toLocaleDateString('fr-FR')}).
              </p>
              <button type="button" onClick={subscribe} data-testid="dt-expiry-renew-btn"
                className="h-8 px-4 rounded-full bg-[#D9B35A] text-black text-xs font-bold hover:bg-[#E9CF8E]">
                Renouveler mon abonnement
              </button>
            </div>
          );
        })()}

        {!info.subscription_active && (
          <div className="rounded-2xl border border-amber-400/30 bg-amber-500/[0.06] p-4" data-testid="dt-subscribe-card">
            <p className="text-sm text-amber-200 mb-3">{t.subNeeded}</p>
            <button onClick={subscribe} disabled={!conventionSigned} data-testid="dt-subscribe-btn"
              title={conventionSigned ? '' : 'Signez d\'abord la convention cadre ci-dessous'}
              className="h-10 px-6 rounded-full bg-[#D9B35A] text-black text-sm font-bold hover:bg-[#E9CF8E] disabled:opacity-40">
              {t.subscribe}
            </button>
            {!conventionSigned && (
              <p className="text-[11px] text-amber-300 mt-2" data-testid="dt-subscribe-convention-note">
                ⚠️ La signature de la convention cadre de partenariat est requise avant l'abonnement.
              </p>
            )}
          </div>
        )}

        <DetaillantConventionCard onSignedChange={setConventionSigned} />

        <DetaillantProfileCard t={t} profile={info.profile} onSaved={load} />

        {info.subscription_active && <DetaillantOfferForm t={t} info={info} onCreated={load} />}

        {info.subscription_active && <DetaillantSalesTable />}

        {info.subscription_active && <DetaillantReviewsCard />}

        {info.subscription_active && <DetaillantFollowersCard />}

        {info.subscription_active && <DetaillantWeeklyRecapsCard />}

        <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-4" data-testid="dt-offers-list">
          <h3 className="text-sm font-bold text-[#E9CF8E] mb-3">{t.myOffers} ({offers.length})</h3>
          {offers.length === 0 && <p className="text-xs text-white/40">—</p>}
          <div className="space-y-2">
            {offers.map((o) => (
              <div key={o.id} className="flex items-center justify-between gap-3 p-2.5 rounded-xl bg-white/[0.03] border border-white/10"
                data-testid={`dt-offer-${o.id}`}>
                <div className="min-w-0">
                  <p className="text-xs font-bold truncate">{o.product_name} · {o.qty_lots} lot(s) ×3 {o.lot_type === 'COMPOSED' ? '(composé)' : ''}</p>
                  <p className="text-[10px] text-white/50 truncate">{o.description}</p>
                  {o.final_price != null && (
                    <p className="text-[10px] text-[#E9CF8E]" data-testid={`dt-offer-price-${o.id}`}>
                      {Number(o.lot_price).toFixed(2)} {o.currency} → <strong>{Number(o.final_price).toFixed(2)} {o.currency}</strong> (−{Number(o.discount_pct).toFixed(0)} %)
                    </p>
                  )}
                  {o.scheduled_start && new Date(o.scheduled_start) > new Date() && (
                    <p className="text-[10px] text-amber-300" data-testid={`dt-offer-countdown-${o.id}`}>
                      ⏳ Programmée — démarre dans {Math.max(0, Math.floor((new Date(o.scheduled_start) - Date.now()) / 3600000))} h ({new Date(o.scheduled_start).toLocaleString('fr-FR')})
                    </p>
                  )}
                  {o.review_note && <p className="text-[10px] text-red-300">Motif : {o.review_note}</p>}
                </div>
                <div className="text-right shrink-0">
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full border"
                    style={{ color: STATUS_COLOR[o.status], borderColor: `${STATUS_COLOR[o.status]}66` }}>
                    {t[o.status.toLowerCase()] || o.status}
                  </span>
                  <p className="text-[10px] text-white/40 mt-1">{o.cost_credits} cr.</p>
                  <button type="button" onClick={() => setCessionOffer(o.id)}
                    data-testid={`dt-offer-cession-btn-${o.id}`}
                    className="mt-1 text-[10px] font-semibold text-[#F2D07A] hover:underline">
                    Fiche de cession
                  </button>
                  {(o.items_detail || []).length > 0 && (
                    <button type="button"
                      onClick={() => downloadAuthedPdf(`/detaillant/offers/${o.id}/label.pdf`, `etiquette-lot-${o.id.slice(0, 8)}.pdf`)}
                      data-testid={`dt-offer-label-btn-${o.id}`}
                      className="block mt-0.5 text-[10px] font-semibold text-emerald-300 hover:underline">
                      Étiquette PDF
                    </button>
                  )}
                  {o.status === 'APPROVED' && (
                    <button type="button"
                      onClick={() => detaillantAPI.saveTemplate(o.id)
                        .then(() => toast.success('Modèle enregistré ✓ — disponible dans « Mes modèles »'))
                        .catch((e) => toast.error(String(e.message || e)))}
                      data-testid={`dt-offer-template-btn-${o.id}`}
                      className="block mt-0.5 text-[10px] font-semibold text-emerald-300 hover:underline">
                      Enregistrer comme modèle
                    </button>
                  )}
                  {o.status === 'PENDING' && (() => {
                    const ageDays = Math.floor((Date.now() - new Date(o.created_at)) / 86400000);
                    const allowed = ageDays >= 30;
                    return (
                      <button type="button" disabled={!allowed}
                        title={allowed ? undefined : `Annulation possible à J+30 (déposée il y a ${ageDays} j)`}
                        onClick={() => detaillantAPI.cancelOffer(o.id)
                          .then((r) => { toast.success(`Offre annulée ✓ — ${r.refunded_credits} crédits remboursés`); load(); })
                          .catch((e) => toast.error(String(e.message || e)))}
                        data-testid={`dt-offer-cancel-btn-${o.id}`}
                        className="block mt-0.5 text-[10px] font-semibold text-red-300 hover:underline disabled:opacity-40 disabled:cursor-not-allowed disabled:no-underline">
                        {allowed ? 'Annuler (J+30 dépassé)' : `Annulable à J+30 (${30 - ageDays} j restants)`}
                      </button>
                    );
                  })()}
                </div>
              </div>
            ))}
          </div>
        </div>
        {cessionOffer && (
          <CessionFicheModal offerId={cessionOffer} onClose={() => setCessionOffer(null)} onSigned={load} />
        )}
      </div>
    </div>
  );
}
