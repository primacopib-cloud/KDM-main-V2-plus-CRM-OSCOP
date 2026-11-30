import { useEffect, useRef, useState } from "react";
import "./App.css";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Toaster } from "./components/ui/sonner";
import { recordVisit } from "./utils/backStack";
import { authAPI } from "./services/api";
import { getMySpace, isAdminUser, SPACE_BY_ROLE } from "./components/navbar/navItems";
import { API, getAuthHeaders } from "./services/http";

// Pages
import LandingPage from "./pages/LandingPage";
import LoginPage from "./pages/LoginPage";
const RedirectInscription = () => <Navigate to={{ pathname: '/adhesion-vendeur', search: window.location.search }} replace />;
// Guard : les espaces privés redirigent les visiteurs vers la connexion
const RequireMember = ({ children, admin = false }) =>
  (localStorage.getItem('user') ? children : <Navigate to={admin ? '/admin/connexion' : '/connexion'} replace />);

// Cloisonnement des espaces : un compte n'accède qu'aux espaces autorisés par son rôle
// (redirection silencieuse vers son espace ; les admins gardent l'accès complet de pilotage).
const SPACE_GUARDS = [
  { prefix: ['/superadmin', '/super-admin', '/admin', '/admin-v2', '/crm', '/crm-partenaires',
    '/reporting-impact', '/reporting-ess', '/lolodrive'],
    except: ['/admin/connexion'], login: '/admin/connexion',
    allow: (u) => isAdminUser(u) },
  { prefix: ['/espace-vendeur', '/vendor'], needsAccess: true,
    allow: (u, sa) => u?.role === 'vendor' || Boolean(u?.vendor_id) || Boolean(sa?.has_vendor_pro) },
  { prefix: ['/espace-acheteur', '/buyer', '/mon-espace'], needsAccess: true,
    allow: (u, sa) => (sa ? Boolean(sa.has_buyer_pro) : true) || !SPACE_BY_ROLE[u?.role] },
  { prefix: ['/espace-pass'], allow: (u) => u?.role === 'TITULAIRE_PASS' },
  { prefix: ['/espace-detaillant'], allow: (u) => u?.role === 'DETAILLANT' },
  { prefix: ['/gerant', '/lolo-point/dashboard'], allow: (u) => u?.role === 'GERANT_LOLO_POINT' },
  { prefix: ['/pos', '/pos-lolodrive'], allow: (u) => ['OPERATEUR_POS', 'GERANT_LOLO_POINT'].includes(u?.role) },
  { prefix: ['/espace-investisseur'], allow: (u) => Boolean(u?.is_investor) },
  { prefix: ['/espace-cooper'], allow: (u) => u?.role === 'COOPER' },
  { prefix: ['/espace-expert'], allow: (u) => u?.role === 'EXPERT' },
];

const readStoredUser = () => {
  try { return JSON.parse(localStorage.getItem('user') || 'null'); } catch { return null; }
};

const SpaceGate = ({ children }) => {
  const { pathname } = useLocation();
  const user = readStoredUser();
  const rule = SPACE_GUARDS.find((r) =>
    !r.except?.includes(pathname) && r.prefix.some((p) => pathname === p || pathname.startsWith(`${p}/`)));
  const cacheKey = user?.id ? `space_access_${user.id}` : null;
  const [access, setAccess] = useState(() => {
    if (!cacheKey) return null;
    try { return JSON.parse(sessionStorage.getItem(cacheKey) || 'null'); } catch { return null; }
  });

  useEffect(() => {
    if (!rule?.needsAccess || !user || isAdminUser(user) || access !== null || !cacheKey) return;
    let alive = true;
    fetch(`${API}/member/space-access`, { credentials: 'include', headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : {}))
      .then((d) => {
        if (!alive) return;
        sessionStorage.setItem(cacheKey, JSON.stringify(d));
        setAccess(d);
      })
      .catch(() => { if (alive) setAccess({}); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  if (!rule) return children;
  if (!user) return <Navigate to={rule.login || '/connexion'} replace />;
  if (isAdminUser(user)) return children;
  if (rule.needsAccess && access === null) return null; // vérification silencieuse des droits
  if (!rule.allow(user, access)) return <Navigate to={getMySpace(user)} replace />;
  return children;
};
import OffersPage from "./pages/OffersPage";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import ResetPasswordPage from "./pages/ResetPasswordPage";
import StatsPage from "./pages/StatsPage";
import AdminPage from "./pages/AdminPage";
import OnboardingPage from "./pages/OnboardingPage";
import CatalogPage from "./pages/CatalogPage";
import OrdersPage from "./pages/OrdersPage";
import AdminV2Page from "./pages/AdminV2Page";
import DocumentsPage from "./pages/DocumentsPage";
import WalletPage from "./pages/WalletPage";
import CrediscopStatementPage from "./pages/CrediscopStatementPage";
import NotificationsPage from "./pages/NotificationsPage";
import LegalPage from "./pages/LegalPage";
import OrderPreviewPage from "./pages/OrderPreviewPage";
import SignatureDemoPage from "./pages/SignatureDemoPage";
import SuperAdminPage from "./pages/SuperAdminPage";
import InvestorSpacePage from "./pages/InvestorSpacePage";
import InvestorPrivilegePage from "./pages/InvestorPrivilegePage";
import ParticuliersPage from "./pages/ParticuliersPage";
import ApiCooperativePage from "./pages/ApiCooperativePage";
import ReceptionProPage from "./pages/ReceptionProPage";
import TerritoiresPage from "./pages/TerritoiresPage";
import PointsRelaisPage from "./pages/PointsRelaisPage";
import PopsNetworkPage from "./pages/PopsNetworkPage";
import LogiscopSpacePage from "./pages/LogiscopSpacePage";
import OscopCheckoutReturnPage from "./pages/OscopCheckoutReturnPage";
import LegalDynamicPage from "./pages/LegalDynamicPage";
import SupplierOscopOrdersPage from "./pages/SupplierOscopOrdersPage";
import FreightCalculatorPage from "./pages/FreightCalculatorPage";
import TenantPage from "./pages/TenantPage";
import ApiDocsPage from "./pages/ApiDocsPage";
import PartnerDevPage from "./pages/PartnerDevPage";
import DynamicOrderPage from "./pages/DynamicOrderPage";
import VendorSpacePage from "./pages/VendorSpacePage";
import CooperSpacePage from "./pages/CooperSpacePage";
import ExpertSpacePage from "./pages/ExpertSpacePage";
import KdmarchePage from "./pages/KdmarchePage";
import SupportContactPage from "./pages/SupportContactPage";
import PartnershipPage from "./pages/PartnershipPage";
import ChangePasswordPage from "./pages/ChangePasswordPage";
import CookieConsent from "./components/CookieConsent";
import AdminProductsPage from "./pages/AdminProductsPage";
import BuyerSpacePage from "./pages/BuyerSpacePage";
import CheckoutPage from "./pages/CheckoutPage";
import ProductCardDemoPage from "./pages/ProductCardDemoPage";
import NotificationsHistoryPage from "./pages/NotificationsHistoryPage";
import AiChatPage from "./pages/AiChatPage";
import VendorOnboardingPage from "./pages/VendorOnboardingPage";
import VerifyAttestationPage from "./pages/VerifyAttestationPage";
import VerifyFinancingPage from "./pages/VerifyFinancingPage";
import TestimonialPage from "./pages/TestimonialPage";
import CourierPage from "./pages/CourierPage";
import { WhatsAppSupport } from "./components/WhatsAppSupport";
import { AiGuideWidget } from "./components/aiguide/AiGuideWidget";
import { LanguagePrefSync } from "./components/LanguagePrefSync";
import VendorActivationPage from "./pages/VendorActivationPage";
import FavoritesPage from "./pages/FavoritesPage";
import ShoppingListsPage from "./pages/ShoppingListsPage";
import ShoppingListDetailPage from "./pages/ShoppingListDetailPage";
import AdminPlansPage from "./pages/AdminPlansPage";
import AdminLoginPage from "./pages/AdminLoginPage";
import PricingPage from "./pages/PricingPage";
import MessagesPage from "./pages/MessagesPage";
import PartnerSignPage from "./pages/PartnerSignPage";
import { FavoritesProvider } from "./components/FavoriteButton";
import BackButton from "./components/BackButton";

// LOLODRIVE by O'SCOP - 7 nouvelles pages
import LolodriveAdminDashboardPage from "./pages/LolodriveAdminDashboardPage";
import PassSpacePage from "./pages/PassSpacePage";
import DetaillantSpacePage from "./pages/DetaillantSpacePage";
import DetaillantConceptPage from "./pages/DetaillantConceptPage";
import PopsShopPage from "./pages/PopsShopPage";
import PopsLeaderboardPage from "./pages/PopsLeaderboardPage";
import PassRegistrationPage from "./pages/PassRegistrationPage";
import PassLolodrivePage from "./pages/PassLolodrivePage";
import PosLolodrivePage from "./pages/PosLolodrivePage";
import LoloPointsAdminPage from "./pages/LoloPointsAdminPage";
import TicketPublicPage from "./pages/TicketPublicPage";
import FinancingTrackingPage from "./pages/FinancingTrackingPage";
import LoloHourAdminPage from "./pages/LoloHourAdminPage";
import CrmPartnersPage from "./pages/CrmPartnersPage";
import EssReportingPage from "./pages/EssReportingPage";
import LoloPointManagerPage from "./pages/LoloPointManagerPage";
import LolodriveCatalogPage from "./pages/LolodriveCatalogPage";
import AuctionsPage from "./pages/AuctionsPage";
import AuctionLotPage from "./pages/AuctionLotPage";
import CoopactBrandPage from "./pages/CoopactBrandPage";
import PaymentReturnPage from "./pages/PaymentReturnPage";
import AuthCallbackPage from "./pages/AuthCallbackPage";
import SsoCmcPage from "./pages/SsoCmcPage";
import SsoStartRelay from "./pages/SsoStartRelay";
import PartnerApplyPage from "./pages/PartnerApplyPage";
import GoogleAuthReturnPage from "./pages/GoogleAuthReturnPage";
import StripeReconciliationPage from "./pages/StripeReconciliationPage";
import GedBridgeAdminPage from "./pages/GedBridgeAdminPage";
import FinanceBridgeAdminPage from "./pages/FinanceBridgeAdminPage";
import ConnectorsAdminPage from "./pages/ConnectorsAdminPage";
import FavoriteAlertsPage from "./pages/FavoriteAlertsPage";
import LogiscopPage from "./pages/LogiscopPage";
import LogicoopSpacePage from "./pages/LogicoopSpacePage";
import OscopPage from "./pages/OscopPage";

const PLATFORM_HOST_SUFFIXES = ['localhost', '127.0.0.1', 'emergent.host', 'emergentagent.com', 'objectifscopoutremer.com'];
const isCustomDomain = !PLATFORM_HOST_SUFFIXES.some(
  (h) => window.location.hostname === h || window.location.hostname.endsWith(`.${h}`) || window.location.hostname.endsWith(h)
);

const ScrollToHash = () => {
  const location = useLocation();
  const prevPath = useRef(location.pathname);
  useEffect(() => {
    recordVisit(location.pathname + location.search);
    if (!location.hash) {
      if (prevPath.current !== location.pathname) window.scrollTo(0, 0);
      prevPath.current = location.pathname;
      return undefined;
    }
    prevPath.current = location.pathname;
    const id = location.hash.slice(1);
    let tries = 0;
    const t = setInterval(() => {
      const el = document.getElementById(id);
      tries += 1;
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        clearInterval(t);
      } else if (tries > 20) {
        clearInterval(t);
      }
    }, 200);
    return () => clearInterval(t);
  }, [location]);
  return null;
};

// /dashboard redirige vers l'espace correspondant au rôle de l'utilisateur connecté
const DashboardRedirect = () => {
  const user = authAPI.getCurrentUser();
  const target = user?.is_investor ? '/espace-investisseur' : getMySpace(user);
  return <Navigate to={target} replace />;
};

function App() {
  return (
    <FavoritesProvider>
    <div className="App">
      <BrowserRouter>
        <ScrollToHash />
        <BackButton />
        <SpaceGate>
        <Routes>
          <Route path="/" element={isCustomDomain ? <TenantPage domainMode /> : <LandingPage />} />
          <Route path="/offres" element={<OffersPage />} />
          <Route path="/connexion" element={<LoginPage />} />
          <Route path="/ticket/:orderId" element={<TicketPublicPage />} />
          <Route path="/suivi-financement/:token" element={<FinancingTrackingPage />} />
          <Route path="/admin/connexion" element={<AdminLoginPage />} />
          <Route path="/inscription" element={<RedirectInscription />} />
          <Route path="/tarifs" element={<PricingPage />} />
          <Route path="/messages" element={<MessagesPage />} />
          <Route path="/signature-partenariat" element={<PartnerSignPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/auth/callback" element={<AuthCallbackPage />} />
          <Route path="/sso/cmc" element={<SsoCmcPage />} />
          <Route path="/sso/start" element={<SsoStartRelay />} />
          <Route path="/devenir-partenaire" element={<PartnerApplyPage />} />
          <Route path="/auth/google/return" element={<GoogleAuthReturnPage />} />
          <Route path="/admin/stripe-reconciliation" element={<StripeReconciliationPage />} />
          <Route path="/admin/ged-bridge" element={<GedBridgeAdminPage />} />
          <Route path="/admin/finance-bridge" element={<FinanceBridgeAdminPage />} />
          <Route path="/admin/connecteurs" element={<ConnectorsAdminPage />} />
          <Route path="/logiscop" element={<LogiscopPage />} />
          <Route path="/logicoop" element={<LogicoopSpacePage />} />
          <Route path="/oscop" element={<OscopPage />} />
          <Route path="/dashboard" element={<DashboardRedirect />} />
          <Route path="/mot-de-passe-oublie" element={<ForgotPasswordPage />} />
          <Route path="/reinitialiser-mot-de-passe" element={<ResetPasswordPage />} />
          <Route path="/statistiques" element={<StatsPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="/admin-v2" element={<AdminV2Page />} />
          <Route path="/onboarding" element={<OnboardingPage />} />
          <Route path="/adhesion" element={<OnboardingPage />} />
          <Route path="/temoignage" element={<TestimonialPage />} />
          <Route path="/livreur" element={<CourierPage />} />
          <Route path="/catalogue" element={<CatalogPage />} />
          <Route path="/commandes" element={<OrdersPage />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/documents-legaux" element={<DocumentsPage />} />
          <Route path="/wallet" element={<WalletPage />} />
          <Route path="/mon-crediscop" element={<CrediscopStatementPage />} />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/zones" element={<WalletPage />} />
          {/* Legal Documents Routes */}
          <Route path="/legal" element={<LegalPage />} />
          <Route path="/legal/:docId" element={<LegalPage />} />
          {/* Order Preview with Stamp */}
          <Route path="/bon-de-commande" element={<OrderPreviewPage />} />
          <Route path="/order-preview" element={<OrderPreviewPage />} />
          {/* SMS Signature Demo */}
          <Route path="/signature" element={<SignatureDemoPage />} />
          <Route path="/signature-sms" element={<SignatureDemoPage />} />
          {/* Super Admin Dashboard */}
          <Route path="/super-admin" element={<SuperAdminPage />} />
          <Route path="/superadmin" element={<RequireMember admin><SuperAdminPage /></RequireMember>} />
          <Route path="/espace-investisseur" element={<InvestorSpacePage />} />
          <Route path="/investisseurs-privilege" element={<InvestorPrivilegePage />} />
          <Route path="/particuliers" element={<ParticuliersPage />} />
          <Route path="/coop-api" element={<ApiCooperativePage />} />
          <Route path="/reglement-reception" element={<ReceptionProPage />} />
          <Route path="/territoires" element={<TerritoiresPage />} />
          <Route path="/points-relais" element={<PointsRelaisPage />} />
          <Route path="/reseau-pops" element={<PopsNetworkPage />} />
          <Route path="/espace-logiscop" element={<LogiscopSpacePage />} />
          <Route path="/espace-fournisseur/commandes-oscop" element={<SupplierOscopOrdersPage />} />
          <Route path="/calculateur-fret" element={<FreightCalculatorPage />} />
          <Route path="/oscop-checkout/retour" element={<OscopCheckoutReturnPage />} />
          {["conditions-vente-oscop", "conditions-offres-partenaires", "conditions-credi-scop-investissement",
            "convention-investisseur", "conditions-fournisseurs-oscop", "politique-paiement-et-remboursement",
            "role-fogedom-scic", "conditions-logistiques-logiscop", "financement-logistique-investisseur"].map((slug) => (
            <Route key={slug} path={`/${slug}`} element={<LegalDynamicPage />} />
          ))}
          <Route path="/t/:slug" element={<TenantPage />} />
          <Route path="/docs-api" element={<ApiDocsPage />} />
          <Route path="/espace-developpeur" element={<PartnerDevPage />} />
          {/* Dynamic Order Form with Zone Preparation Options */}
          <Route path="/bon-de-commande-dynamique" element={<DynamicOrderPage />} />
          <Route path="/dynamic-order" element={<DynamicOrderPage />} />
          {/* Vendor Space - Espace Vendeur */}
          <Route path="/espace-vendeur" element={<RequireMember><VendorSpacePage /></RequireMember>} />
          <Route path="/espace-cooper" element={<CooperSpacePage />} />
          <Route path="/espace-expert" element={<ExpertSpacePage />} />
          <Route path="/changer-mot-de-passe" element={<ChangePasswordPage />} />
          <Route path="/kdmarche" element={<KdmarchePage />} />
          <Route path="/contact" element={<SupportContactPage />} />
          <Route path="/support" element={<SupportContactPage />} />
          <Route path="/partenariat" element={<PartnershipPage />} />
          <Route path="/vendor" element={<RequireMember><VendorSpacePage /></RequireMember>} />
          {/* Admin Products Validation */}
          <Route path="/admin/produits" element={<AdminProductsPage />} />
          <Route path="/admin/products" element={<AdminProductsPage />} />
          {/* Buyer Space - Espace Acheteur Pro */}
          <Route path="/espace-acheteur" element={<BuyerSpacePage />} />
          <Route path="/buyer" element={<BuyerSpacePage />} />
          <Route path="/mon-espace" element={<BuyerSpacePage />} />
          {/* Checkout with Dynamic Order & Signature */}
          <Route path="/checkout" element={<CheckoutPage />} />
          <Route path="/paiement" element={<CheckoutPage />} />
          {/* Product Card Demo */}
          <Route path="/fiche-produit" element={<ProductCardDemoPage />} />
          <Route path="/product-card" element={<ProductCardDemoPage />} />
          {/* Notifications History */}
          <Route path="/notifications" element={<NotificationsHistoryPage />} />
          <Route path="/assistant-ia" element={<AiChatPage />} />
          <Route path="/adhesion-vendeur" element={<VendorOnboardingPage />} />
          <Route path="/verifier-attestation/:id" element={<VerifyAttestationPage />} />
          <Route path="/verifier-financement/:id" element={<VerifyFinancingPage />} />
          <Route path="/activation-vendeur" element={<VendorActivationPage />} />
          <Route path="/historique-notifications" element={<NotificationsHistoryPage />} />
          {/* Favorites */}
          <Route path="/favoris" element={<FavoritesPage />} />
          <Route path="/favorites" element={<FavoritesPage />} />
          <Route path="/alertes-favoris" element={<FavoriteAlertsPage />} />
          {/* Shopping Lists */}
          <Route path="/listes-achats" element={<ShoppingListsPage />} />
          <Route path="/shopping-lists" element={<ShoppingListsPage />} />
          <Route path="/listes-achats/:listId" element={<ShoppingListDetailPage />} />
          <Route path="/shopping-lists/:listId" element={<ShoppingListDetailPage />} />
          {/* Super Admin - Plans & Credits Management */}
          <Route path="/admin/plans" element={<AdminPlansPage />} />
          <Route path="/admin/plans-credits" element={<AdminPlansPage />} />
          {/* ====================================================== */}
          {/* LOLODRIVE by O'SCOP — 7 modules                           */}
          {/* ====================================================== */}
          <Route path="/lolodrive" element={<RequireMember admin><LolodriveAdminDashboardPage /></RequireMember>} />
          <Route path="/lolodrive/dashboard" element={<LolodriveAdminDashboardPage />} />
          <Route path="/pass" element={<PassLolodrivePage />} />
          <Route path="/pass-lolodrive/inscription" element={<PassRegistrationPage />} />
          <Route path="/pass-lolodrive" element={<PassLolodrivePage />} />
          <Route path="/espace-pass" element={<PassSpacePage />} />
          <Route path="/espace-detaillant" element={<DetaillantSpacePage />} />
          <Route path="/detaillant" element={<DetaillantConceptPage />} />
          <Route path="/pops/:userId" element={<PopsShopPage />} />
          <Route path="/pops" element={<PopsLeaderboardPage />} />
          <Route path="/pos" element={<PosLolodrivePage />} />
          <Route path="/pos-lolodrive" element={<PosLolodrivePage />} />
          <Route path="/admin/lolo-points" element={<LoloPointsAdminPage />} />
          <Route path="/lolo-point/dashboard" element={<LoloPointManagerPage />} />
          <Route path="/gerant" element={<LoloPointManagerPage />} />
          <Route path="/admin/lolo-hour" element={<LoloHourAdminPage />} />
          <Route path="/crm" element={<CrmPartnersPage />} />
          <Route path="/crm-partenaires" element={<CrmPartnersPage />} />
          <Route path="/reporting-impact" element={<EssReportingPage />} />
          <Route path="/reporting-ess" element={<EssReportingPage />} />
          <Route path="/catalogue-lolodrive" element={<LolodriveCatalogPage />} />
          <Route path="/encheres" element={<AuctionsPage />} />
          <Route path="/encheres/lot/:reference" element={<AuctionLotPage />} />
          <Route path="/coopact" element={<CoopactBrandPage />} />
          <Route path="/paiement/retour" element={<PaymentReturnPage />} />
          <Route path="/paiement/annule" element={<PaymentReturnPage />} />
        </Routes>
        </SpaceGate>
        <WhatsAppSupport />
        <AiGuideWidget />
        <LanguagePrefSync />
      </BrowserRouter>
      <Toaster position="top-right" richColors />
    </div>
    </FavoritesProvider>
  );
}

export default App;
        <CookieConsent />
