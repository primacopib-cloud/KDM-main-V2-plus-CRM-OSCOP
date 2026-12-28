import i18n from '@/i18n';
import { lazy, Suspense, useState, useEffect, useCallback } from 'react';
import { useLocation } from 'react-router-dom';
import { BarChart3, Loader2 } from 'lucide-react';
import { Tabs, TabsContent } from '../components/ui/tabs';
import { toast } from 'sonner';
import ProductCatalogManager from '../components/ProductCatalogManager';
import AdvancedStatsCharts from '../components/AdvancedStatsCharts';
import { useNotificationWebSocket } from '../components/NotificationToast';
import { BreadcrumbPill } from '../components/Breadcrumb';
import { SuperAdminHeader } from '../components/superadmin/SuperAdminHeader';
import { PrintHeader } from '../components/PrintHeader';
import { PrintFooter } from '../components/PrintFooter';
import { DashboardTab } from '../components/superadmin/DashboardTab';
import { UsersTab, OrdersTab } from '../components/superadmin/UsersOrdersTabs';
import { TeamRolesTab } from '../components/superadmin/TeamRolesTab';
import { BuyersTab } from '../components/superadmin/BuyersTab';
import { RarAdminPanel } from '../components/admin/RarAdminPanel';
import { TaxonomyTab } from '../components/superadmin/TaxonomyTab';
import { VendorCreditsTab } from '../components/superadmin/VendorCreditsTab';
import { LogicoopPanel } from '../components/superadmin/LogicoopPanel';
import { LogiscopTransportAdminPanel } from '../components/superadmin/LogiscopTransportAdminPanel';
import { PartnerApplicationsPanel } from '../components/superadmin/PartnerApplicationsPanel';
import { LoloPointsContactPanel } from '../components/superadmin/LoloPointsContactPanel';
import { SupportTicketsTab } from '../components/superadmin/SupportTicketsTab';
import { MemberRegistryTab } from '../components/superadmin/MemberRegistryTab';
import { SpacesRegistryPanel } from '../components/superadmin/SpacesRegistryPanel';
import { AuditJournalPanel } from '../components/superadmin/AuditJournalPanel';
import { CoopersConventionsTab } from '../components/superadmin/CoopersConventionsTab';
import { VendorAdhesionsPanel } from '../components/superadmin/VendorAdhesionsPanel';
import { AccountingTab } from '../components/superadmin/AccountingTab';
import { PurchaseResaleTab } from '../components/superadmin/PurchaseResaleTab';
import { FinancingProductsPanel } from '../components/superadmin/FinancingProductsPanel';
import { ServiceCreditsPanel } from '../components/superadmin/ServiceCreditsPanel';
import { InvestorPlansAdminPanel } from '../components/superadmin/InvestorPlansAdminPanel';
import { PurchaseNeedsPanel } from '../components/superadmin/PurchaseNeedsPanel';
import { CommunityInvoicesPanel } from '../components/superadmin/CommunityInvoicesPanel';
import { ProInvitationsPanel } from '../components/superadmin/ProInvitationsPanel';
import { BoardAcceptancesPanel } from '../components/superadmin/BoardAcceptancesPanel';
import { ProVisitorShowcasePanel } from '../components/superadmin/ProVisitorShowcasePanel';
import { ProductCountriesPanel } from '../components/superadmin/ProductCountriesPanel';
import { LegalPagesPanel } from '../components/superadmin/LegalPagesPanel';
import { FogedomPanelWithOps } from '../components/superadmin/FogedomPanelWithOps';
import { StaffRolesPanel } from '../components/superadmin/StaffRolesPanel';
import { InvestorApplicationsPanel } from '../components/superadmin/InvestorApplicationsPanel';
import { PrivilegePacksRegistry } from '../components/superadmin/PrivilegePacksRegistry';
import { FinancingInterestsPanel } from '../components/superadmin/FinancingInterestsPanel';
import { FreightRatesPanel } from '../components/superadmin/FreightRatesPanel';
import { AirRatesPanel } from '../components/superadmin/AirRatesPanel';
import { MarginsChart, ReminderSettings, AuditRegisterPanel, DisputedOrdersPanel } from '../components/superadmin/PurchaseResaleExtras';
import { ProfilesSpacesTab } from '../components/superadmin/ProfilesSpacesTab';
import { AnnouncementsTab } from '../components/superadmin/AnnouncementsTab';
import { FlashPromosTab } from '../components/superadmin/FlashPromosTab';
import { PromoExtensionLog } from '../components/superadmin/PromoExtensionLog';
import { CpcAdminTab } from '../components/superadmin/CpcAdminTab';
import { ConsultationsTab } from '../components/superadmin/ConsultationsTab';
import { PartnerConventionsTab } from '../components/superadmin/PartnerConventionsTab';
import { AdminContractsTab } from '../components/superadmin/AdminContractsTab';
import { EmailPreviewsTab } from '../components/superadmin/EmailPreviewsTab';
import { EcosystemHealthTab } from '../components/superadmin/EcosystemHealthTab';
import { AiChatAdminTab } from '../components/superadmin/AiChatAdminTab';
import { GuidiaStatsPanel } from '../components/superadmin/GuidiaStatsPanel';
import { OracleAuditCard } from '../components/superadmin/OracleAuditCard';
import { WhatsAppCampaignsCard } from '../components/superadmin/WhatsAppCampaignsCard';
import { VeilleArchiveCard } from '../components/superadmin/VeilleArchiveCard';
import { SpotsCard } from '../components/superadmin/SpotsCard';
import { PopsSpotsAdminCard } from '../components/superadmin/PopsSpotsAdminCard';
import { PartnersAdminCard } from '../components/superadmin/PartnersAdminCard';
import { CharteGridCard } from '../components/superadmin/CharteGridCard';
import { DemandesAdminTab } from '../components/superadmin/DemandesAdminTab';
import { ShowcasePartnersPanel } from '../components/superadmin/ShowcasePartnersPanel';
import { SharePreviewTester } from '../components/superadmin/SharePreviewTester';
import { PassRegistrationsPanel } from '../components/superadmin/PassRegistrationsPanel';
import { PassPlansPanel } from '../components/superadmin/PassPlansPanel';
import { LicensesPanel } from '../components/superadmin/LicensesPanel';
import { ApiKeysPanel } from '../components/superadmin/ApiKeysPanel';
import { ApiSubscriptionsPanel } from '../components/superadmin/ApiSubscriptionsPanel';
import { AIAgentsPanel } from '../components/superadmin/AIAgentsPanel';

const PrimacopPanel = lazy(() => import('../components/primacop/PrimacopPanel'));

const API_URL = process.env.REACT_APP_BACKEND_URL;

export default function SuperAdminPage() {
  const [kpis, setKpis] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [activities, setActivities] = useState([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState('dashboard');
  const [period, setPeriod] = useState('month');
  const location = useLocation();

  useEffect(() => {
    const tab = new URLSearchParams(location.search).get('tab');
    if (tab) setActiveTab(tab);
  }, [location.search]);

  // WebSocket notifications
  const { isConnected } = useNotificationWebSocket(
    JSON.parse(localStorage.getItem('user') || 'null')?.id,
    true // isAdmin
  );

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [kpisRes, alertsRes, activityRes] = await Promise.all([
        fetch(`${API_URL}/api/superadmin/kpis?period=${period}`).then(r => r.json()),
        fetch(`${API_URL}/api/superadmin/alerts`).then(r => r.json()),
        fetch(`${API_URL}/api/superadmin/recent-activity`).then(r => r.json())
      ]);

      setKpis(kpisRes);
      setAlerts(alertsRes.alerts || []);
      setActivities(activityRes.activities || []);
    } catch (err) {
      console.error('Failed to fetch data:', err);
      toast.error(i18n.t('adm.erreur_de_chargement_des_donnees'));
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // Auto-actualisation silencieuse des chiffres toutes les 2 minutes
  useEffect(() => {
    const id = setInterval(fetchData, 120000);
    return () => clearInterval(id);
  }, [fetchData]);

  const [refreshKey, setRefreshKey] = useState(0);
  const handleRefresh = () => {
    fetchData();
    setRefreshKey((k) => k + 1);
    toast.success(i18n.t('adm.donnees_actualisees', 'Données actualisées'));
  };

  if (loading && !kpis) {
    return (
      <div className="min-h-screen flex items-center justify-center" style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }}>
        <Loader2 className="w-8 h-8 animate-spin text-[#D9B35A]" />
      </div>
    );
  }

  return (
    <div
      className="min-h-screen text-white"
      style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }}
    >
      <PrintHeader />
      <PrintFooter />
      <SuperAdminHeader
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        period={period}
        setPeriod={setPeriod}
        onRefresh={handleRefresh}
        isConnected={isConnected}
      />

      <main className="max-w-[1400px] mx-auto px-5 py-8">
        <div className="mb-6">
          <BreadcrumbPill />
        </div>

        <Tabs key={refreshKey} value={activeTab} onValueChange={setActiveTab}>
          <TabsContent value="dashboard">
            <DashboardTab
              kpis={kpis}
              alerts={alerts}
              activities={activities}
              period={period}
              setActiveTab={setActiveTab}
            />
          </TabsContent>

          <TabsContent value="catalog">
            <ProductCatalogManager onProductSaved={fetchData} />
            <ProVisitorShowcasePanel />
            <ProductCountriesPanel />
          </TabsContent>

          <TabsContent value="alibaba">
            <Suspense fallback={<p role="status">Chargement du module Alibaba…</p>}>
              <PrimacopPanel />
            </Suspense>
          </TabsContent>

          <TabsContent value="stats">
            <div className="space-y-6">
              <div className="flex items-center justify-between mb-6">
                <div>
                  <h2 className="text-xl font-bold text-white flex items-center gap-2">
                    <BarChart3 className="w-5 h-5 text-[#D9B35A]" />
                    {i18n.t('adm.statistiques_avancees')}
                  </h2>
                  <p className="text-white/60 text-sm mt-1">
                    {i18n.t('adm.analyses_tendances')}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-white/40">{i18n.t('adm.periode')}</span>
                  <select
                    value={period}
                    onChange={(e) => setPeriod(e.target.value)}
                    className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-sm text-white/80"
                  >
                    <option value="week">{i18n.t('adm.7_derniers_jours')}</option>
                    <option value="month">{i18n.t('adm.30_derniers_jours')}</option>
                    <option value="quarter">{i18n.t('adm.trimestre')}</option>
                    <option value="year">{i18n.t('adm.annee')}</option>
                  </select>
                </div>
              </div>

              <AdvancedStatsCharts period={period} />
            </div>
          </TabsContent>

          <TabsContent value="users">
            <UsersTab kpis={kpis} />
          </TabsContent>

          <TabsContent value="roles">
            <TeamRolesTab />
            <StaffRolesPanel />
          </TabsContent>

          <TabsContent value="buyers">
            <BuyersTab />
            <RarAdminPanel />
          </TabsContent>

          <TabsContent value="taxonomy">
            <TaxonomyTab />
          </TabsContent>

          <TabsContent value="credits">
            <VendorCreditsTab />
            <PassPlansPanel />
          </TabsContent>

          <TabsContent value="logicoop" className="space-y-6">
            <LogicoopPanel />
            <LoloPointsContactPanel />
            <LogiscopTransportAdminPanel />
            <FreightRatesPanel />
            <AirRatesPanel />
            <PartnerApplicationsPanel />
          </TabsContent>

          <TabsContent value="support">
            <SupportTicketsTab />
          </TabsContent>

          <TabsContent value="registry" className="space-y-6">
            <SpacesRegistryPanel />
            <MemberRegistryTab />
            <AuditJournalPanel />
          </TabsContent>

          <TabsContent value="conventions">
            <VendorAdhesionsPanel />
            <CoopersConventionsTab />
          </TabsContent>

          <TabsContent value="accounting">
            <AccountingTab />
          </TabsContent>

          <TabsContent value="achat-revente">
            <PurchaseResaleTab />
            <FinancingProductsPanel />
            <MarginsChart />
            <ReminderSettings />
            <DisputedOrdersPanel />
            <FogedomPanelWithOps />
            <InvestorApplicationsPanel />
            <PrivilegePacksRegistry />
            <FinancingInterestsPanel />
            <AuditRegisterPanel />
          </TabsContent>

          <TabsContent value="partnerships">
            <PartnerConventionsTab />
            <PartnersAdminCard />
            <div className="mt-6"><CharteGridCard /></div>
          </TabsContent>

          <TabsContent value="announcements">
            <AnnouncementsTab />
          </TabsContent>

          <TabsContent value="showcase" className="space-y-6">
            <ShowcasePartnersPanel />
            <SharePreviewTester />
            <LicensesPanel />
            <LegalPagesPanel />
          </TabsContent>

          <TabsContent value="api-erp" className="space-y-6">
            <ApiSubscriptionsPanel />
            <ApiKeysPanel />
          </TabsContent>

          <TabsContent value="ai-agents">
            <AIAgentsPanel />
          </TabsContent>

          <TabsContent value="promos">
            <FlashPromosTab />
            <PromoExtensionLog />
          </TabsContent>

          <TabsContent value="cpc">
            <CpcAdminTab />
            <ServiceCreditsPanel />
            <InvestorPlansAdminPanel />
          </TabsContent>

          <TabsContent value="consultations">
            <ConsultationsTab />
          </TabsContent>

          <TabsContent value="profiles">
            <ProfilesSpacesTab />
          </TabsContent>

          <TabsContent value="contracts">
            <AdminContractsTab />
          </TabsContent>

          <TabsContent value="orders">
            <OrdersTab kpis={kpis} />
          </TabsContent>

          <TabsContent value="emails">
            <EmailPreviewsTab />
          </TabsContent>

          <TabsContent value="ai-chat">
            <AiChatAdminTab />
            <OracleAuditCard />
            <WhatsAppCampaignsCard />
            <VeilleArchiveCard />
            <SpotsCard />
            <PopsSpotsAdminCard />
            <GuidiaStatsPanel />
          </TabsContent>

          <TabsContent value="demandes">
            <PurchaseNeedsPanel />
            <BoardAcceptancesPanel />
            <CommunityInvoicesPanel />
            <ProInvitationsPanel />
            <DemandesAdminTab />
            <PassRegistrationsPanel />
          </TabsContent>

          <TabsContent value="ecosystem">
            <EcosystemHealthTab />
          </TabsContent>
        </Tabs>
      </main>
    </div>
  );
}
