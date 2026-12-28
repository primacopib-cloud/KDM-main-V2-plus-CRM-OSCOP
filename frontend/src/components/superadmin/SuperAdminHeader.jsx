import i18n from '@/i18n';
import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  LayoutDashboard, Users, Package, ShoppingCart, RefreshCw, Shield, BarChart3, ShieldCheck, Layers, ShoppingBag, Coins, LifeBuoy, BookUser, Handshake, FileSignature, Mail, Network, Sparkles, Send, Calculator, UsersRound, Megaphone, Zap, Ticket, Scale, Truck, Images, Plug, Bot, Repeat, Printer,
} from 'lucide-react';
import { Button } from '../ui/button';
import { Tabs, TabsList, TabsTrigger } from '../ui/tabs';
import { partners } from '../../data/mock';
import { ConnectionStatus } from '../NotificationToast';
import NotificationsDropdown from '../NotificationsDropdown';
import NavigationHistoryDropdown from '../NavigationHistoryDropdown';
import { apiCall } from '../../services/http';
import { BrandLogos } from '../BrandLogos';
import { HeaderBackButton } from '../HeaderBackButton';
import LanguageSwitcher from '../LanguageSwitcher';
import { SpaceHeaderActions } from '../SpaceHeaderActions';

const useOpenTicketsCount = () => {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const load = () => apiCall('/support/admin/open-count').then((d) => setCount(d.open)).catch(() => {});
    load();
    const interval = setInterval(load, 60000);
    return () => clearInterval(interval);
  }, []);
  return count;
};

const useDownConnectorsCount = () => {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const load = () => apiCall('/connectors/health-status')
      .then((d) => setCount((d.statuses || []).filter((s) => s.status === 'ERROR').length))
      .catch(() => {});
    load();
    const interval = setInterval(load, 60000);
    return () => clearInterval(interval);
  }, []);
  return count;
};

const useCampaignAlertsCount = () => {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const load = () => apiCall('/admin/campaigns/alerts/count').then((d) => setCount(d.count || 0)).catch(() => {});
    load();
    const interval = setInterval(load, 120000);
    return () => clearInterval(interval);
  }, []);
  return count;
};

const NAV_LINKS = [
  { to: '/', label: i18n.t('adm.accueil') },
  { to: '/espace-acheteur', label: i18n.t('adm.espace_acheteur') },
  { to: '/espace-vendeur', label: i18n.t('adm.espace_vendeur') },
  { to: '/catalogue', label: i18n.t('adm.catalogue') },
  { to: '/admin-v2', label: i18n.t('adm.admin_orgs') },
  { to: '/admin/produits', label: i18n.t('adm.validation') },
  { to: '/admin/plans', label: 'Plans & Crédits' },
  { to: '/admin/connecteurs', label: 'Connecteurs' },
];

const TABS = [
  { value: 'dashboard', label: i18n.t('adm.dashboard'), icon: LayoutDashboard },
  { value: 'stats', label: i18n.t('adm.statistiques'), icon: BarChart3 },
  { value: 'catalog', label: i18n.t('adm.catalogue'), icon: Package },
  { value: 'alibaba', label: 'Alibaba PRIMACOP', icon: Plug },
  { value: 'users', label: i18n.t('adm.utilisateurs'), icon: Users },
  { value: 'roles', label: i18n.t('adm.team_tab'), icon: ShieldCheck },
  { value: 'buyers', label: 'Espace Acheteur', icon: ShoppingBag },
  { value: 'taxonomy', label: 'Catégories & Taxes', icon: Layers },
  { value: 'credits', label: 'Crédits & IA', icon: Coins },
  { value: 'support', label: 'Support', icon: LifeBuoy },
  { value: 'registry', label: 'Registres', icon: BookUser },
  { value: 'conventions', label: 'Conventions', icon: Handshake },
  { value: 'partnerships', label: 'Partenariats', icon: FileSignature },
  { value: 'announcements', label: 'Annonces', icon: Megaphone },
  { value: 'showcase', label: 'Vitrine & Licences', icon: Images },
  { value: 'api-erp', label: 'API & ERP', icon: Plug },
  { value: 'ai-agents', label: 'Agents IA', icon: Bot },
  { value: 'promos', label: 'Promos flash', icon: Zap },
  { value: 'cpc', label: "CREDI'SCOP", icon: Ticket },
  { value: 'achat-revente', label: 'Achat-Revente', icon: Repeat },
  { value: 'consultations', label: "Bourse COOP'ACT", icon: Scale },
  { value: 'logicoop', label: 'LOGICOOP', icon: Truck },
  { value: 'accounting', label: 'Comptabilité', icon: Calculator },
  { value: 'profiles', label: 'Profils & Espaces', icon: UsersRound },
  { value: 'contracts', label: 'Contrats', icon: FileSignature },
  { value: 'orders', label: i18n.t('adm.commandes'), icon: ShoppingCart },
  { value: 'emails', label: 'Emails', icon: Mail },
  { value: 'ai-chat', label: 'Chat IA', icon: Sparkles },
  { value: 'demandes', label: 'Demandes', icon: Send },
  { value: 'ecosystem', label: 'Écosystème', icon: Network },
];

export const SuperAdminHeader = ({
  activeTab, setActiveTab, period, setPeriod, onRefresh, isConnected,
}) => {
  const openTickets = useOpenTicketsCount();
  const downConnectors = useDownConnectorsCount();
  const campaignAlerts = useCampaignAlertsCount();
  return (
  <header
    className={activeTab === 'alibaba' ? 'relative z-50' : 'sticky top-0 z-50'}
    style={{
      background: 'rgba(30,12,52,0.94)',
      backdropFilter: 'blur(10px)',
      borderBottom: '1px solid rgba(212,175,55,0.32)'
    }}
  >
    <div className={`max-w-[1400px] mx-auto px-5 py-3 flex items-center justify-between ${activeTab === 'alibaba' ? 'overflow-x-auto' : ''}`}>
      <div className="flex items-center gap-4">
        <HeaderBackButton fallback="/" withLabel={false} />
        <Link to="/" className="flex items-center gap-2">
          <BrandLogos size="sm" />
        </Link>
        <div className="h-6 w-px bg-white/10" />
        <div className="flex items-center gap-2">
          <Shield className="w-4 h-4 text-[#EF4444]" />
          <span className="text-sm font-semibold text-white/90">{i18n.t('adm.super_admin')}</span>
        </div>
      </div>

      {/* Quick Navigation */}
      <nav className="hidden lg:flex items-center gap-1">
        {NAV_LINKS.map((l) => (
          <Link
            key={l.to}
            to={l.to}
            className="px-3 py-1.5 text-xs text-white/60 hover:text-white hover:bg-white/5 rounded-lg transition-colors"
          >
            {l.label}
          </Link>
        ))}
      </nav>

      <div className="flex items-center gap-3">
        <LanguageSwitcher className="hidden xl:flex" />
        <NavigationHistoryDropdown variant="dark" />
        <NotificationsDropdown />
        <ConnectionStatus isConnected={isConnected} />

        {/* Period Selector */}
        <select
          value={period}
          onChange={(e) => setPeriod(e.target.value)}
          className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-sm text-white/80"
        >
          <option value="day">{i18n.t('adm.aujourd_hui')}</option>
          <option value="week">{i18n.t('adm.cette_semaine')}</option>
          <option value="month">{i18n.t('adm.ce_mois')}</option>
          <option value="year">{i18n.t('adm.cette_annee')}</option>
          <option value="all">{i18n.t('adm.tout')}</option>
        </select>

        <Button
          variant="outline"
          size="sm"
          onClick={() => window.print()}
          data-testid="print-mode-btn"
          title="Imprimer en noir sur blanc"
          className="border-white/10 hover:bg-white/5"
        >
          <Printer className="w-4 h-4 mr-1" />
          Imprimer
        </Button>

        <Button
          variant="outline"
          size="sm"
          onClick={onRefresh}
          className="border-white/10 hover:bg-white/5"
        >
          <RefreshCw className="w-4 h-4 mr-1" />
          {i18n.t('adm.actualiser')}
        </Button>

        <SpaceHeaderActions showFavorites={false} />
      </div>
    </div>

    {/* Tabs Navigation */}
    <div className="max-w-[1400px] mx-auto px-5 pb-3">
      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList className="bg-white/[0.04] border border-white/[0.08] p-1 rounded-xl h-auto flex-wrap justify-start gap-y-1">
          {TABS.map((t) => (
            <TabsTrigger
              key={t.value}
              value={t.value}
              data-testid={`superadmin-tab-${t.value}`}
              className="data-[state=active]:bg-[#D9B35A]/20 data-[state=active]:text-[#D9B35A] rounded-lg"
            >
              <t.icon className="w-4 h-4 mr-1.5" />
              {t.label}
              {t.value === 'support' && openTickets > 0 && (
                <span
                  className="ml-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-bold inline-flex items-center justify-center"
                  data-testid="support-open-count-badge"
                >
                  {openTickets > 9 ? '9+' : openTickets}
                </span>
              )}
              {t.value === 'consultations' && campaignAlerts > 0 && (
                <span
                  className="ml-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-bold inline-flex items-center justify-center animate-pulse"
                  title={`${campaignAlerts} campagne(s) proche(s) de la clôture avec des lots sans offre`}
                  data-testid="campaign-alerts-badge"
                >
                  {campaignAlerts > 9 ? '9+' : campaignAlerts}
                </span>
              )}
              {t.value === 'ecosystem' && downConnectors > 0 && (
                <span
                  className="ml-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-bold inline-flex items-center justify-center animate-pulse"
                  title={`${downConnectors} application(s) du Hub en panne`}
                  data-testid="ecosystem-down-count-badge"
                >
                  {downConnectors > 9 ? '9+' : downConnectors}
                </span>
              )}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
    </div>
  </header>
  );
};
