import { FlashPromoBanner } from '../components/FlashPromoBanner';
import { PromoPassBanner } from '../components/landing/PromoPassBanner';
import i18n from '@/i18n';
import { SearchSuggest, addRecentSearch } from '../components/catalog/SearchSuggest';
import { ZoneAddonDialog } from '../components/catalog/ZoneAddonDialog';
import { useState, useEffect, useCallback } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import {
  ShoppingCart, Search, Filter, Package, ArrowLeft, Plus, Minus, Trash2,
  MapPin, ChevronDown, Loader2, Check, X, Tag, Building2,
  Calendar, CreditCard, Clock, Heart
} from 'lucide-react';

import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Badge } from '../components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Checkbox } from '../components/ui/checkbox';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '../components/ui/select';
import {
  Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger, SheetFooter,
} from '../components/ui/sheet';
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogFooter,
} from '../components/ui/dialog';

import { partners } from '../data/mock';
import { authAPI, catalogAPI, zonesAPIV2, ordersAPIV2, installmentAPI, zoneAddonAPI } from '../services/api';
import { BreadcrumbPill } from '../components/Breadcrumb';
import NavigationHistoryDropdown from '../components/NavigationHistoryDropdown';
import { FavoriteButton, useFavorites } from '../components/FavoriteButton';

import { formatPrice, MIN_INSTALLMENT_CENTS } from '../components/catalog/catalogUtils';
import { CatalogHeader } from '../components/catalog/CatalogHeader';
import { ProductsGrid } from '../components/catalog/ProductsGrid';
import { DeliveryDialog, DeliveryStatus } from '../components/primacop/Delivery';
import { CatalogFiltersNotices } from '../components/catalog/CatalogFiltersNotices';
import { CatalogZoneMap } from '../components/catalog/CatalogZoneMap';
import { CheckoutDialog } from '../components/catalog/CheckoutDialog';
import { FloatingMiniCart } from '../components/catalog/FloatingMiniCart';

// Pays du catalogue (filtre à drapeaux) — le dernier choix est mémorisé (kdm_last_country)
const WORLD_COUNTRIES = [
  ['GUADELOUPE', 'gp', 'Guadeloupe'], ['MARTINIQUE', 'mq', 'Martinique'],
  ['GUYANE', 'gf', 'Guyane'], ['REUNION', 're', 'La Réunion'], ['MAYOTTE', 'yt', 'Mayotte'],
  ['CUBA', 'cu', 'Cuba'], ['HAITI', 'ht', 'Haïti'], ['BRESIL', 'br', 'Brésil'], ['MAROC', 'ma', 'Maroc'],
  ['FRANCE', 'fr', 'France'], ['SENEGAL', 'sn', 'Sénégal'], ['COTE-DIVOIRE', 'ci', "Côte d'Ivoire"],
  ['AFRIQUE-DU-SUD', 'za', 'Afrique du Sud'], ['MADAGASCAR', 'mg', 'Madagascar'], ['MAURICE', 'mu', 'Maurice'],
];
const WORLD_CODES = WORLD_COUNTRIES.map(([code]) => code);
const saveLastCountry = (code) => { try { localStorage.setItem('kdm_last_country', code); } catch { /* quota */ } };
const getLastCountry = () => { try { return localStorage.getItem('kdm_last_country'); } catch { return null; } };

export default function CatalogPage() {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [catalogError, setCatalogError] = useState('');
  
  // Catalog data
  const [categories, setCategories] = useState([]);
  const [products, setProducts] = useState([]);
  const [sharedSheet, setSharedSheet] = useState(null);
  const [deliveryProduct, setDeliveryProduct] = useState(null);
  const deliveryOrder = new URLSearchParams(window.location.search).get('primacop_order');
  const [pickupLocations, setPickupLocations] = useState([]);
  const [zones, setZones] = useState([]);
  const [entitledZones, setEntitledZones] = useState(null);
  const [addonZone, setAddonZone] = useState(null);

  const handleZoneChange = (code) => {
    // Les pays du monde (hors zones Outre-mer tarifées) sont libres pour tous
    const isDomZone = zones.some((z) => z.code === code);
    if (code !== 'ALL' && isDomZone && Array.isArray(entitledZones) && !entitledZones.includes(code)) {
      setAddonZone(zones.find((z) => z.code === code) || { code, name: code });
      return;
    }
    saveLastCountry(code);
    setSelectedZone(code);
  };

  const handleZoneActivated = (code) => {
    setEntitledZones((prev) => (Array.isArray(prev) ? [...prev, code] : prev));
    saveLastCountry(code);
    setSelectedZone(code);
  };
  
  // Filters
  const [selectedCategory, setSelectedCategory] = useState('all');
  const [saleFilter, setSaleFilter] = useState('all');
  const [financingOnly, setFinancingOnly] = useState(false);
  const [selectedIncoterm, setSelectedIncoterm] = useState('all');
  const [selectedDeliveryType, setSelectedDeliveryType] = useState('all');
  const [selectedAvailZone, setSelectedAvailZone] = useState('all');
  const [minRating, setMinRating] = useState('all');
  const [sortByRating, setSortByRating] = useState(false);
  const [selectedZone, setSelectedZone] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [searchFocused, setSearchFocused] = useState(false);
  
  // Cart state
  const [cart, setCart] = useState({ items: [], subtotal_ht_cents: 0 });
  const [cartOpen, setCartOpen] = useState(false);
  const [cartLoading, setCartLoading] = useState(false);
  
  // Checkout
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [selectedPickup, setSelectedPickup] = useState('');
  const [orderNotes, setOrderNotes] = useState('');
  const [submittingOrder, setSubmittingOrder] = useState(false);
  
  // Installment payment
  const [useInstallment, setUseInstallment] = useState(false);
  const [installmentPlan, setInstallmentPlan] = useState(null);
  const [installmentLoading, setInstallmentLoading] = useState(false);
  
  // Min amount for installment (5500€ HT = 550000 cents)

  // Load initial data
  const visitorPreview = new URLSearchParams(window.location.search).has('visitor');
  useEffect(() => {
    const init = async () => {
      const isAuth = !visitorPreview && authAPI.isAuthenticated();

      try {
        let userData = null;
        if (isAuth) {
          userData = await authAPI.getMe();
          setUser(userData);
        }

        // Load zones, entitlements and categories in parallel
        const [zonesData, categoriesData, myZonesData] = await Promise.all([
          zonesAPIV2.list().catch((error) => {
            console.error('Zones loading error:', error);
            return [];
          }),
          catalogAPI.getCategories().catch((error) => {
            console.error('Categories loading error:', error);
            return [];
          }),
          isAuth ? catalogAPI.myZones().catch(() => null) : Promise.resolve(null),
        ]);

        setZones(zonesData);
        setCategories(categoriesData);

        // Ouverture directe dans une famille (?famille= depuis l'accueil pro)
        const famParam = new URLSearchParams(window.location.search).get('famille');
        if (famParam) {
          const FAM_RX = {
            alimentaire: /aliment|épicerie|frais|surgel|boisson/i,
            btp: /matér|équip|btp|construction|outil/i,
            agriculture: /agri|végét|jardin|semence/i,
            commerce: /hygi|bazar|commerce|entretien|ménage/i,
          };
          const rx = FAM_RX[famParam];
          const match = rx && categoriesData.find((c) => rx.test(c.name || ''));
          if (match) setSelectedCategory(match.id);
        }
        const entitled = !isAuth ? null : (myZonesData?.is_admin ? null : (myZonesData?.entitled || []));
        setEntitledZones(entitled);

        // Le catalogue doit rester chargeable même si la liste des zones est indisponible.
        const zoneParam = new URLSearchParams(window.location.search).get('zone');
        const saved = getLastCountry();
        const savedIsDom = saved && zonesData.some((z) => z.code === saved);
        const savedValid = saved && (saved === 'ALL' || savedIsDom || WORLD_CODES.includes(saved))
          && !(savedIsDom && Array.isArray(entitled) && !entitled.includes(saved));
        const defaultZone = zoneParam && (zonesData.some((z) => z.code === zoneParam) || WORLD_CODES.includes(zoneParam))
          ? zoneParam : (savedValid ? saved : 'ALL');
        setSelectedZone(defaultZone);

        const [productsData, locationsData] = await Promise.all([
          catalogAPI.getProducts({ zoneCode: defaultZone }).catch((error) => {
            console.error('Products loading error:', error);
            setCatalogError(i18n.t('catalog.unavailable_msg'));
            return [];
          }),
          catalogAPI.getPickupLocations().catch(() => []),
        ]);
        setProducts(Array.isArray(productsData) ? productsData : []);
        setPickupLocations(Array.isArray(locationsData) ? locationsData : []);

        // Deep-link fiche produit partagée : /catalogue?produit={id} → ouverture directe de la fiche détaillée
        const sharedId = new URLSearchParams(window.location.search).get('produit');
        if (sharedId) {
          try {
            const shared = await catalogAPI.getProduct(sharedId, defaultZone);
            if (shared?.name) setSharedSheet(shared);
          } catch { /* produit introuvable : catalogue complet */ }
        }

        // Load cart (membres connectés uniquement)
        if (isAuth) {
        try {
          const cartData = await catalogAPI.getCart();
          setCart(cartData);
          (cartData.alerts || []).filter(a => a.new).forEach(a => {
            if (a.type === 'PRICE_CHANGED') {
              toast.warning(`Prix modifié : ${a.product_name} — ${(a.old_price_ht_cents / 100).toFixed(2)} € → ${(a.new_price_ht_cents / 100).toFixed(2)} € HT`);
            } else if (a.type === 'UNAVAILABLE') {
              toast.error(`Produit indisponible : ${a.product_name}`);
            } else if (a.type === 'AVAILABLE_AGAIN') {
              toast.success(`De nouveau disponible : ${a.product_name}`);
            }
          });
        } catch (e) {
          // Cart may not exist yet
          console.log('No cart found');
        }
        }

      } catch (error) {
        console.error('Init error:', error);
        setCatalogError(i18n.t('catalog.unavailable_msg'));
        toast.error('Erreur de chargement');
      } finally {
        setLoading(false);
      }
    };

    init();
  }, [navigate]);

  // Retour de paiement Stripe zone additionnelle
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sessionId = params.get('session_id');
    if (params.get('zone_payment') === 'success' && sessionId) {
      window.history.replaceState({}, '', '/catalogue');
      let attempts = 0;
      const poll = async () => {
        attempts += 1;
        try {
          const d = await zoneAddonAPI.status(sessionId);
          if (d.activated) {
            toast.success(`Zone ${d.zone_name || d.zone_code} activée !`, {
              description: 'Les tarifs de cette zone sont maintenant accessibles.',
            });
            handleZoneActivated(d.zone_code);
            return;
          }
          if (d.payment_status === 'unpaid' && attempts < 6) setTimeout(poll, 2000);
        } catch { /* ignore */ }
      };
      poll();
    } else if (params.get('zone_payment') === 'cancelled') {
      window.history.replaceState({}, '', '/catalogue');
      toast.info(i18n.t('catalog.zone_payment_cancelled'));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Load products when zone or category changes
  const loadProducts = useCallback(async () => {
    if (!selectedZone) return;
    
    try {
      setCatalogError('');
      if (visitorPreview) {
        const sp = new URLSearchParams({ zone_code: selectedZone });
        if (selectedCategory && selectedCategory !== 'all') sp.append('category_id', selectedCategory);
        if (searchTerm) sp.append('search', searchTerm);
        if (selectedIncoterm && selectedIncoterm !== 'all') sp.append('incoterm', selectedIncoterm);
        if (selectedDeliveryType && selectedDeliveryType !== 'all') sp.append('delivery_type', selectedDeliveryType);
        if (selectedAvailZone && selectedAvailZone !== 'all') sp.append('availability_zone', selectedAvailZone);
        const r = await fetch(`${process.env.REACT_APP_BACKEND_URL}/api/v2/catalog/products?${sp}`, { credentials: 'omit' });
        setProducts(await r.json());
        return;
      }
      const params = { zoneCode: selectedZone };
      if (selectedCategory && selectedCategory !== 'all') {
        params.categoryId = selectedCategory;
      }
      if (searchTerm) {
        params.search = searchTerm;
      }
      if (selectedIncoterm && selectedIncoterm !== 'all') {
        params.incoterm = selectedIncoterm;
      }
      if (selectedDeliveryType && selectedDeliveryType !== 'all') {
        params.deliveryType = selectedDeliveryType;
      }
      if (selectedAvailZone && selectedAvailZone !== 'all') {
        params.availabilityZone = selectedAvailZone;
      }
      if (minRating !== 'all') {
        params.minRating = minRating;
      }
      if (sortByRating) {
        params.sort = 'rating';
      }
      
      const data = await catalogAPI.getProducts(params);
      setProducts(data);
    } catch (error) {
      console.error('Error loading products:', error);
      setCatalogError(i18n.t('catalog.refresh_failed'));
    }
  }, [selectedZone, selectedCategory, searchTerm, selectedIncoterm, selectedDeliveryType, selectedAvailZone, minRating, sortByRating]);

  useEffect(() => {
    if (selectedZone) {
      loadProducts();
      // Load pickup locations for zone (toutes si « Tous les territoires »)
      catalogAPI.getPickupLocations(selectedZone === 'ALL' ? null : selectedZone).then(setPickupLocations).catch(console.error);
      // Sync cart with selected zone (members only)
      if (authAPI.isAuthenticated()) {
        catalogAPI.getCart(selectedZone === 'ALL' ? null : selectedZone).then(setCart).catch(() => {});
      }
    }
  }, [selectedZone, loadProducts]);

  // Add to cart
  const handleAddToCart = async (product) => {
    if (!user) {
      toast.info(i18n.t('catalog.visiteur_connexion'), {
        action: { label: 'Adhérer', onClick: () => navigate('/tarifs') },
      });
      return;
    }
    if (!product.price_visible) {
      toast.error(i18n.t('catalog.toast_prix_indispo'));
      return;
    }
    if (product.primacop_delivery) {
      if (!visitorPreview && product.sale_model === 'PARTNER_DIRECT_SALE') setDeliveryProduct(product);
      return;
    }

    setCartLoading(true);
    try {
      const updatedCart = await catalogAPI.addToCart(product.id, product.min_order_qty || 1, selectedZone);
      setCart(updatedCart);
      toast.success(i18n.t('catalog.toast_ajoute_panier', { name: product.name }));
    } catch (error) {
      if ((error.message || '').includes('Rechargez vos crédits')) {
        toast.error(error.message, {
          action: { label: 'Recharger mes crédits', onClick: () => window.location.assign('/mon-crediscop') },
          duration: 8000,
        });
      } else {
        toast.error(error.message || 'Erreur lors de l\'ajout');
      }
    } finally {
      setCartLoading(false);
    }
  };

  // Update cart item quantity
  const handleUpdateQuantity = async (itemId, newQuantity) => {
    if (newQuantity < 1) {
      handleRemoveFromCart(itemId);
      return;
    }

    setCartLoading(true);
    try {
      // Remove and re-add with new quantity
      await catalogAPI.removeFromCart(itemId);
      const item = cart.items.find(i => i.id === itemId);
      if (item) {
        const updatedCart = await catalogAPI.addToCart(item.product_id, newQuantity);
        setCart(updatedCart);
      }
    } catch (error) {
      toast.error(i18n.t('catalog.toast_maj_erreur'));
    } finally {
      setCartLoading(false);
    }
  };

  // Remove from cart
  const handleRemoveFromCart = async (itemId) => {
    setCartLoading(true);
    try {
      await catalogAPI.removeFromCart(itemId);
      setCart(prev => ({
        ...prev,
        items: prev.items.filter(i => i.id !== itemId),
        subtotal_ht_cents: prev.items
          .filter(i => i.id !== itemId)
          .reduce((sum, i) => sum + (i.line_total_ht_cents || 0), 0),
      }));
      toast.success(i18n.t('catalog.toast_retire_panier'));
    } catch (error) {
      toast.error('Erreur lors de la suppression');
    } finally {
      setCartLoading(false);
    }
  };

  // Calculate installment plan when cart changes or installment is selected
  useEffect(() => {
    const calculateInstallment = async () => {
      if (!cart.subtotal_ht_cents || cart.subtotal_ht_cents < MIN_INSTALLMENT_CENTS) {
        setInstallmentPlan(null);
        setUseInstallment(false);
        return;
      }
      
      setInstallmentLoading(true);
      try {
        const plan = await installmentAPI.calculate(cart.subtotal_ht_cents);
        setInstallmentPlan(plan);
      } catch (error) {
        console.error('Installment calculation error:', error);
        setInstallmentPlan(null);
      } finally {
        setInstallmentLoading(false);
      }
    };
    
    if (checkoutOpen && cart.subtotal_ht_cents >= MIN_INSTALLMENT_CENTS) {
      calculateInstallment();
    }
  }, [checkoutOpen, cart.subtotal_ht_cents]);

  // Submit order
  const handleSubmitOrder = async () => {
    if (!selectedPickup) {
      toast.error(i18n.t('checkout.toast_select_enlevement'));
      return;
    }

    if (!cart.id || cart.items.length === 0) {
      toast.error('Votre panier est vide');
      return;
    }

    setSubmittingOrder(true);
    try {
      const order = await ordersAPIV2.create(cart.id, selectedPickup, orderNotes || null, useInstallment);
      
      if (useInstallment && order.is_installment) {
        toast.success(i18n.t('catalog.toast_commande_4x', { number: order.order_number }));
      } else {
        toast.success(i18n.t('checkout.toast_commande_creee', { number: order.order_number }));
      }
      
      setCart({ items: [], subtotal_ht_cents: 0 });
      setCheckoutOpen(false);
      setCartOpen(false);
      setUseInstallment(false);
      setInstallmentPlan(null);
      navigate('/commandes');
    } catch (error) {
      toast.error(error.message || 'Erreur lors de la commande');
    } finally {
      setSubmittingOrder(false);
    }
  };

  // Calculate cart totals
  const cartItemCount = cart.items?.reduce((sum, item) => sum + item.quantity, 0) || 0;
  const cartTotal = cart.subtotal_ht_cents || cart.items?.reduce((sum, item) => sum + (item.line_total_ht_cents || 0), 0) || 0;

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center" style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }}>
        <Loader2 className="w-8 h-8 animate-spin text-[#D9B35A]" />
      </div>
    );
  }

  return (
    <div className="min-h-screen" style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }} data-testid="catalog-page">
      <FlashPromoBanner placement="catalog" />
      <PromoPassBanner />
      <CatalogHeader
        zones={zones}
        products={products}
        entitledZones={entitledZones}
        selectedZone={selectedZone}
        setSelectedZone={handleZoneChange}
        cart={cart}
        cartOpen={cartOpen}
        setCartOpen={setCartOpen}
        cartLoading={cartLoading}
        cartItemCount={cartItemCount}
        cartTotal={cartTotal}
        handleUpdateQuantity={handleUpdateQuantity}
        handleRemoveFromCart={handleRemoveFromCart}
        handleAddToCart={handleAddToCart}
        navigate={navigate}
      />
      {/* Main Content */}
      <div className="max-w-[1280px] mx-auto px-5 py-6">
        {/* Breadcrumb (membres uniquement — les visiteurs restent dans le contexte Accueil) */}
        {authAPI.isAuthenticated() && (
          <div className="mb-4">
            <BreadcrumbPill />
          </div>
        )}

        {/* Title & Search */}
        {user && !visitorPreview && deliveryOrder && <DeliveryStatus key={deliveryOrder} orderId={deliveryOrder} />}
        {user && !visitorPreview && deliveryProduct && <DeliveryDialog key={deliveryProduct.id}
          product={deliveryProduct} onClose={() => setDeliveryProduct(null)} />}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-6">
          <div>
            <h1 className="text-2xl font-bold mb-1">{i18n.t('catalog.catalogue_kdmarche')}</h1>
            <p className="text-white/60 text-sm">
              {products.length > 0
                ? i18n.t('catalog.disponibles', { count: products.length })
                : (catalogError || i18n.t('catalog.error_title'))}
            </p>
          </div>
          
          <div className="flex gap-3">
            <Select value={selectedZone || 'ALL'} onValueChange={handleZoneChange}>
              <SelectTrigger className="h-10 w-[190px] bg-white/[0.04] border-white/10 text-white text-sm" data-testid="catalog-country-filter">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">
                  <span className="inline-flex items-center gap-2">{i18n.t('catalog.all_countries')}</span>
                </SelectItem>
                {WORLD_COUNTRIES.map(([code, flag, label]) => (
                  <SelectItem key={code} value={code}>
                    <span className="inline-flex items-center gap-2">
                      <img src={`https://flagcdn.com/w20/${flag}.png`} alt="" width={18} height={12} className="rounded-[2px]" />
                      {label}
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="relative flex-1 md:w-64">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-white/40" />
              <Input
                placeholder={i18n.t('catalog.rechercher')}
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { addRecentSearch(searchTerm); loadProducts(); } }}
                onFocus={() => setSearchFocused(true)}
                onBlur={() => setTimeout(() => setSearchFocused(false), 150)}
                className="pl-9 h-10 bg-white/[0.04] border-white/10 text-white placeholder:text-white/40"
              />
              <SearchSuggest term={searchTerm} onPick={setSearchTerm} focused={searchFocused} />
            </div>
            <Button variant="outline" onClick={loadProducts} className="border-white/10">
              <Search className="w-4 h-4" />
            </Button>
          </div>
        </div>

        {/* Sélecteur de zone par carte */}
        <CatalogZoneMap selectedZone={selectedZone} onZoneSelect={handleZoneChange} />

        <CatalogFiltersNotices
          categories={categories}
          selectedCategory={selectedCategory}
          setSelectedCategory={setSelectedCategory}
          selectedIncoterm={selectedIncoterm}
          setSelectedIncoterm={setSelectedIncoterm}
          selectedDeliveryType={selectedDeliveryType}
          setSelectedDeliveryType={setSelectedDeliveryType}
          selectedAvailZone={selectedAvailZone}
          setSelectedAvailZone={setSelectedAvailZone}
          minRating={minRating}
          setMinRating={setMinRating}
          sortByRating={sortByRating}
          setSortByRating={setSortByRating}
          zoneName={selectedZone === 'ALL' ? i18n.t('catalog.all_territories') : (zones.find((z) => z.code === selectedZone)?.name || selectedZone)}
          saleFilter={saleFilter}
          setSaleFilter={setSaleFilter}
          financingOnly={financingOnly}
          setFinancingOnly={setFinancingOnly}
          products={products}
          user={user}
          navigate={navigate}
        />

        {catalogError && (
          <div role="alert" className="mb-5 flex flex-col gap-3 rounded-2xl border border-amber-300/30 bg-amber-300/10 p-5 text-amber-50 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm">{catalogError}</p>
            <Button variant="outline" onClick={loadProducts} className="border-amber-200/30 text-amber-50 hover:bg-amber-200/10">
              {i18n.t('catalog.retry')}
            </Button>
          </div>
        )}

                  {!catalogError && (
            <ProductsGrid
              products={(saleFilter === 'all' ? products : products.filter((p) => (p.sale_model || 'PARTNER_DIRECT_SALE') === saleFilter)).filter((p) => !financingOnly || p.financing_eligible)}
              cart={cart}
              cartLoading={cartLoading}
              handleAddToCart={handleAddToCart}
              onDelivery={user && !visitorPreview ? setDeliveryProduct : null}
              initialSheetProduct={sharedSheet}
            />
          )}

      </div>

      <FloatingMiniCart
        itemCount={cartItemCount}
        totalCents={cartTotal}
        onOpen={() => setCartOpen(true)}
      />

      <CheckoutDialog
        cart={cart}
        cartItemCount={cartItemCount}
        cartTotal={cartTotal}
        checkoutOpen={checkoutOpen}
        setCheckoutOpen={setCheckoutOpen}
        pickupLocations={pickupLocations}
        selectedPickup={selectedPickup}
        setSelectedPickup={setSelectedPickup}
        orderNotes={orderNotes}
        setOrderNotes={setOrderNotes}
        submittingOrder={submittingOrder}
        handleSubmitOrder={handleSubmitOrder}
        useInstallment={useInstallment}
        setUseInstallment={setUseInstallment}
        installmentPlan={installmentPlan}
        installmentLoading={installmentLoading}
      />
      <ZoneAddonDialog
        zone={addonZone}
        onClose={() => setAddonZone(null)}
        onActivated={handleZoneActivated}
      />
    </div>
  );
}
