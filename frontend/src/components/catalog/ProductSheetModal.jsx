import { useState } from 'react';
import { Timer, Package, ShoppingCart, Loader2, ChevronLeft, ChevronRight, BadgeCheck } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../ui/dialog';
import { Badge } from '../ui/badge';
import { Button } from '../ui/button';
import { tData } from '@/i18n/tData';
import i18n from '@/i18n';
import { langKey } from '@/i18n/fmt';
import { useCatalogPromos, bestPromos } from './ProductPromoBadges';
import { DeliveryButton } from '../primacop/Delivery';

const eur = (cents) => `${((cents || 0) / 100).toFixed(2).replace('.', ',')} €`;

// « fin dans X h Y min » / « X j Y h »
const fmtLeft = (ms) => {
  const d = Math.floor(ms / 86400000);
  const h = Math.floor((ms % 86400000) / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  if (d > 0) return `${d} j ${h} h`;
  if (h > 0) return `${h} h ${String(m).padStart(2, '0')} min`;
  return `${m} min`;
};

export const ProductSheetModal = ({ product, onClose, onAddToCart, cartLoading, onDelivery }) => {
  const [idx, setIdx] = useState(0);
  const promos = useCatalogPromos();
  if (!product) return null;
  // Bandeau urgence : promo du produit se terminant dans moins de 24 h
  const discount = product.primacop_delivery ? null : bestPromos(promos, product).discount;
  const promoLeft = discount?.ends_at ? new Date(discount.ends_at).getTime() - Date.now() : null;
  const showUrgency = promoLeft !== null && promoLeft > 0 && promoLeft < 86400000;
  const imgs = (product.images || []).map((i) => i.url || i).filter(Boolean);
  const incoterms = [...new Set([
    ...(product.incoterms ? Object.values(product.incoterms).flat() : []),
    ...(product.incoterm ? [product.incoterm] : []),
  ])];
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl bg-[#2c1247] border-white/15 text-white max-h-[85vh] overflow-y-auto" data-testid="product-sheet-modal">
        <DialogHeader>
          <DialogTitle className="text-xl text-white pr-8" data-testid="product-sheet-title">
            {product.translations?.[langKey()]?.name || tData(product.name) || product.name}
          </DialogTitle>
        </DialogHeader>
        {showUrgency && (
          <div className="flex items-center gap-2 rounded-lg bg-red-500/15 border border-red-400/40 px-3 py-2 animate-pulse"
            data-testid="sheet-promo-urgency">
            <Timer className="w-4 h-4 text-red-300 shrink-0" />
            <span className="text-sm font-bold text-red-300">
              ⚡ Promo −{discount.value_percent}% : fin dans {fmtLeft(promoLeft)}
            </span>
            <span className="text-xs text-red-200/70 ml-auto hidden sm:inline">{discount.name}</span>
          </div>
        )}
        <div className="grid sm:grid-cols-2 gap-5">
          <div className="relative rounded-xl overflow-hidden product-thumb-light aspect-square flex items-center justify-center" data-testid="product-sheet-gallery">
            {imgs.length > 0 ? (
              <>
                <img src={imgs[idx % imgs.length]} alt={product.name} className="w-full h-full object-contain p-2" />
                {imgs.length > 1 && (
                  <>
                    <button type="button" aria-label="Photo précédente"
                      onClick={() => setIdx((i) => (i - 1 + imgs.length) % imgs.length)}
                      className="absolute left-2 top-1/2 -translate-y-1/2 bg-black/50 hover:bg-black/70 rounded-full p-1.5 text-white"
                      data-testid="product-sheet-gallery-prev">
                      <ChevronLeft className="w-5 h-5" />
                    </button>
                    <button type="button" aria-label="Photo suivante"
                      onClick={() => setIdx((i) => (i + 1) % imgs.length)}
                      className="absolute right-2 top-1/2 -translate-y-1/2 bg-black/50 hover:bg-black/70 rounded-full p-1.5 text-white"
                      data-testid="product-sheet-gallery-next">
                      <ChevronRight className="w-5 h-5" />
                    </button>
                    <div className="absolute bottom-2 left-1/2 -translate-x-1/2 flex gap-1.5">
                      {imgs.map((_, i) => (
                        <button key={i} type="button" onClick={() => setIdx(i)} aria-label={`Photo ${i + 1}`}
                          data-testid={`product-sheet-gallery-dot-${i}`}
                          className={`w-2 h-2 rounded-full ${i === idx % imgs.length ? 'bg-[#D9B35A]' : 'bg-white/40'}`} />
                      ))}
                    </div>
                  </>
                )}
              </>
            ) : (
              <Package className="w-16 h-16 text-white/20" />
            )}
          </div>
          <div className="space-y-3">
            {!product.primacop_delivery && product.promo_days_left != null && (
              <div className="w-fit px-3 py-1.5 rounded-md text-xs font-bold flex items-center gap-1.5 text-black bg-[#D9B35A] shadow-lg animate-pulse"
                data-testid="product-sheet-promo-countdown">
                <Timer size={13} />
                Promo — se termine dans {product.promo_days_left} jour{product.promo_days_left > 1 ? 's' : ''}
              </div>
            )}
            {product.price_visible && product.price_ht_cents ? (
              <div data-testid="product-sheet-price">
                {!product.primacop_delivery && product.savings_percent ? (
                  <Badge className="bg-[#D4AF37]/20 text-[#D4AF37] border-0 text-xs mb-1">-{product.savings_percent}%</Badge>
                ) : null}
                <p className="text-3xl font-bold text-[#D9B35A]">
                  {eur(product.price_ht_cents)} <span className="text-sm font-normal text-white/50">HT</span>
                </p>
                {!product.primacop_delivery && product.original_price_ht_cents && product.original_price_ht_cents > product.price_ht_cents && (
                  <p className="text-base text-white/40 line-through" data-testid="product-sheet-old-price">
                    {eur(product.original_price_ht_cents)}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-sm text-[#D9B35A]/90">Tarif réservé aux adhérents</p>
            )}
            <p className="text-xs text-white/50">Réf. {product.sku}{product.unit ? ` · ${product.unit}` : ''}</p>
            <div className="flex items-center gap-1.5 text-[11px] text-white/60" data-testid="product-sheet-seller">
              <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-white overflow-hidden shrink-0">
                <img
                  src={product.sale_model === 'OSCOP_DIRECT_RESALE' ? '/logos/oscop.webp' : '/logos/kdmarche-pro-gold.webp'}
                  alt={product.sale_model === 'OSCOP_DIRECT_RESALE' ? "O'SCOP — Objectif SCOP Outremer" : 'KDMARCHÉ Pro'}
                  className="no-logo-chip w-5 h-5 object-contain"
                  data-testid="product-sheet-seller-logo" />
              </span>
              <span>
                Vendu et facturé par <b className="text-white/85">
                  {product.sale_model === 'OSCOP_DIRECT_RESALE' ? "O'SCOP — SCIC SAS OBJECTIF SCOP OUTREMER" : (product.seller_name || 'le partenaire vendeur référencé')}
                </b>
              </span>
              {product.supplier_verified && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold text-emerald-300 bg-emerald-400/15 border border-emerald-400/30" data-testid="product-sheet-verified-badge">
                  <BadgeCheck className="w-3 h-3" /> Partenaire vérifié
                </span>
              )}
            </div>
            {product.description && (
              <p className="text-sm text-white/75 leading-relaxed" data-testid="product-sheet-description">
                {tData(product.description) || product.description}
              </p>
            )}
            {(product.available_zones || []).length > 0 && (
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] uppercase tracking-wide text-white/40">Zones :</span>
                {product.available_zones.map((z) => (
                  <span key={z} className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">{z}</span>
                ))}
              </div>
            )}
            {!product.primacop_delivery && incoterms.length > 0 && (
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[10px] uppercase tracking-wide text-white/40">Incoterms :</span>
                {incoterms.map((c) => (
                  <span key={c} className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-[#D9B35A]/15 text-[#D9B35A] border border-[#D9B35A]/30">{c}</span>
                ))}
              </div>
            )}
            {!product.primacop_delivery && !product.in_stock && (
              <p className="text-xs text-red-400">Rupture de stock sur ce territoire</p>
            )}
            {product.primacop_delivery ? (
              <DeliveryButton product={product} onDelivery={onDelivery && ((item) => { onClose(); onDelivery(item); })} />
            ) : onAddToCart && (
              <Button
                onClick={() => onAddToCart(product)}
                disabled={!product.price_visible || !product.in_stock || cartLoading}
                className="w-full bg-[#D9B35A] hover:bg-[#c9a34a] text-black font-bold"
                data-testid="product-sheet-add-to-cart">
                {cartLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <ShoppingCart className="w-4 h-4 mr-2" />}
                Ajouter au panier
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
};
