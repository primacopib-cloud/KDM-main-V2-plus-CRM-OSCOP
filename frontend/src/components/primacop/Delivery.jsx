import { useEffect, useRef, useState } from 'react';
import { CreditCard, Package, RefreshCw, Truck } from 'lucide-react';
import { apiCall } from '../../services/http';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../ui/dialog';
import { Btn, cents, date, enc, Field, Stat, Tag, Tick } from './Primitives';

const paymentLabels = {
  succeeded: 'Paiement confirmé', paid: 'Paiement confirmé', pending: 'Paiement à confirmer', review: 'Paiement en vérification',
  refunded: 'Remboursement confirmé', cancelled: 'Paiement annulé', failed: 'Paiement refusé',
};
const stages = {
  sent: 'Commande transmise', partial: 'Livraison partielle', delivered: 'Livré', pending: 'En attente',
  shipped: 'Expédié', returned: 'Retourné', delayed: 'Retard signalé', in_transit: 'En transit',
};
const deliveryModes = { direct: 'Livraison directe', groupage: 'Groupage via un entrepôt en Chine' };
const validId = (id) => /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}$/.test(id || '');
const help = <a className="font-medium text-[#E5C478] underline underline-offset-4" href="/contact">Demander un devis à KDMARCHÉ</a>;

function useDelivery(path) {
  const [counter, setCounter] = useState(0);
  const [data, setData] = useState(null);
  const [issue, setIssue] = useState('');
  useEffect(() => {
    let active = true;
    setIssue('');
    setData(null);
    if (!path) {
      setIssue('Référence invalide.');
      return;
    }
    apiCall('/primacop' + path).then((value) => {
      if (active) setData(value);
    }).catch((e) => {
      if (active) setIssue(e instanceof SyntaxError || e instanceof TypeError ?
        'Service momentanément indisponible.' : e.message);
    });
    return () => { active = false; };
  }, [path, counter]);
  return { data, issue, reload: () => setCounter((n) => n + 1) };
}

export function DeliveryButton({ product, onDelivery, showPrice }) {
  if (!onDelivery || !product.price_visible) {
    return <p className="text-sm text-[#E5C478]">Livraison réservée aux adhérents habilités</p>;
  }
  if (!product.in_stock || product.sale_model !== 'PARTNER_DIRECT_SALE') {
    return <p className="text-sm text-white/80">Livraison à confirmer. {help}</p>;
  }
  return <div className="space-y-2">
    {showPrice && <p className="font-semibold text-[#E5C478]">{cents(product.price_ht_cents)} HT
      <span className="text-xs font-normal text-white/70"> par unité</span>
    </p>}
    <button type="button" onClick={() => onDelivery(product)} data-testid={'primacop-delivery-' + product.sku}
      className="flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-[#D9B35A] px-3 py-2 text-sm font-semibold text-[#29113F] hover:bg-[#E5C478]">
      <Truck aria-hidden="true" size={16} />Livraison PRIMACOP
    </button>
  </div>;
}

function validOffer(offer, productId) {
  return offer?.product_id === productId && Boolean(offer.quote_version) &&
    Number.isInteger(offer.quantity) && offer.quantity > 0 &&
    Number.isInteger(offer.days) && offer.days > 0 && Boolean(offer.carrier && offer.incoterm) &&
    ['direct', 'groupage'].includes(offer.delivery_mode) && /^971[0-9]{2}$/.test(offer.postal_code) &&
    [offer.subtotal_ht_cents, offer.tax_cents, offer.total_ttc_cents].every((n) => Number.isSafeInteger(n) && n >= 0) &&
    offer.total_ttc_cents > 0 && offer.subtotal_ht_cents + offer.tax_cents === offer.total_ttc_cents &&
    offer.due_on_delivery_cents === 0 && Boolean(offer.included) && Date.parse(offer.expires_at) > Date.now();
}

function DeliveryForm({ offer, productId, busy, setBusy }) {
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState('');
  const requestId = useRef('');
  const active = useRef(false);
  const submit = async (e) => {
    e.preventDefault();
    if (busy || active.current || !accepted) return;
    if (!validOffer(offer, productId)) {
      setError('Devis expiré ou incomplet. Rouvrez l’offre avant tout règlement.');
      return;
    }
    const fields = new FormData(e.currentTarget);
    const address = {
      contact: fields.get('contact').trim(), street: fields.get('street').trim(), city: fields.get('city').trim(),
      postal_code: offer.postal_code, phone: fields.get('phone').replace(/[\s.-]/g, ''),
    };
    if (!/^\+590[0-9]{9}$/.test(address.phone) || !address.contact || !address.street || !address.city) {
      setError('Renseignez le destinataire, son adresse et un numéro au format +590 suivi de 9 chiffres.');
      return;
    }
    active.current = true;
    setBusy(true);
    setError('');
    try {
      // Même identifiant lors d’une nouvelle tentative après coupure réseau.
      if (!requestId.current) requestId.current = window.crypto.randomUUID();
      const session = await apiCall('/primacop/checkout', {
        method: 'POST', headers: { 'X-Requested-With': 'XMLHttpRequest' },
        body: JSON.stringify({ product_id: productId, quote_version: offer.quote_version,
          request_id: requestId.current, accepted: true, address }),
      });
      const url = new URL(session.url);
      if (url.origin !== 'https://checkout.stripe.com' || url.username || url.password || !validId(session.order_id)) {
        throw new Error('Lien de règlement invalide. Contactez KDMARCHÉ.');
      }
      window.location.assign(url.toString());
    } catch (reason) {
      setError(reason instanceof TypeError || reason instanceof SyntaxError
        ? 'Règlement à vérifier. Consultez vos commandes avant de réessayer.' : reason.message);
      setAccepted(false);
      active.current = false;
      setBusy(false);
    }
  };

  return <form className="min-w-0 space-y-4" onSubmit={submit}>
    <section className="space-y-4 rounded-xl border border-white/15 bg-white/5 p-4">
      <div>
        <p className="mb-1 text-xs font-medium text-white/70">Vendu et facturé par KDMARCHÉ · PRIMACOP</p>
        <h3 className="font-semibold">{offer.quantity} × {offer.product_name}</h3>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Stat label={deliveryModes[offer.delivery_mode]}>{offer.carrier} · {offer.days} jours</Stat>
        <Stat label="Incoterm et destination">{offer.incoterm} · {offer.postal_code} Guadeloupe</Stat>
        <Stat label="Total HT">{cents(offer.subtotal_ht_cents)}</Stat>
        <Stat label="TVA">{cents(offer.tax_cents)}</Stat>
        <Stat label="Total à régler"><span className="text-xl text-[#E5C478]">{cents(offer.total_ttc_cents)} TTC</span></Stat>
        <Stat label="À payer à réception">{cents(offer.due_on_delivery_cents)}</Stat>
      </div>
      <p className="text-sm text-white/80">{offer.included}</p>
      <p className="text-xs text-white/70">Offre valable jusqu’au {date(offer.expires_at)} en Guadeloupe. Commande séparée du panier.</p>
    </section>
    <fieldset disabled={busy} className="grid min-w-0 gap-3 sm:grid-cols-2" onChange={() => setAccepted(false)}>
      <legend className="mb-2 font-semibold">Adresse de livraison</legend>
      <Field label="Destinataire" name="contact" autoComplete="shipping name" maxLength={140} required />
      <Field label="Téléphone (+590 puis 9 chiffres)" type="tel" name="phone" autoComplete="shipping tel"
        placeholder="+590 XXX XX XX XX" maxLength={24} required />
      <div className="sm:col-span-2">
        <Field label="Numéro, voie et complément" name="street" autoComplete="shipping street-address" maxLength={140} required />
      </div>
      <Field label="Commune" name="city" autoComplete="shipping address-level2" maxLength={140} required />
      <Field label="Code postal du devis" value={offer.postal_code} readOnly />
    </fieldset>
    <p className="text-xs text-white/75">Votre adresse relève d’un autre code postal ? {help}.</p>
    <Tick required checked={accepted} disabled={busy} onChange={(e) => setAccepted(e.target.checked)}>
      Je confirme la quantité, l’adresse, la livraison et le total TTC. Mes coordonnées seront communiquées aux intervenants chargés de la livraison.
    </Tick>
    {error && <div role="alert" className="space-y-1 text-sm text-rose-100">
      <p>Livraison à confirmer. {error}</p>{help}
    </div>}
    <Btn icon={CreditCard} type="submit" tone="gold" disabled={!accepted || busy}>
      {busy ? 'Vérification du devis…' : 'Continuer vers Stripe · ' + cents(offer.total_ttc_cents)}
    </Btn>
  </form>;
}

export function DeliveryDialog({ product, onClose }) {
  const { data: offer, issue, reload } = useDelivery(validId(product.id) ? '/offers/' + enc(product.id) : '');
  const [busy, setBusy] = useState(false);
  const valid = validOffer(offer, product.id);
  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <DialogContent aria-describedby={undefined} data-testid="primacop-delivery-dialog"
        className="max-h-[90vh] w-[calc(100%-1rem)] max-w-xl overflow-y-auto border-white/15 bg-[#2c1247] p-4 text-left text-white [overflow-wrap:anywhere] sm:p-6">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 pr-6 text-lg font-semibold">
            <Truck size={20} aria-hidden="true" className="text-[#E5C478]" /> Livraison PRIMACOP
          </DialogTitle>
        </DialogHeader>
        {issue || (offer && !valid) ? <section role="alert" className="space-y-3">
          <p>Livraison à confirmer. {issue || 'Devis expiré ou incomplet.'}</p>
          <p>{help}</p>
          <Btn icon={RefreshCw} onClick={reload}>Actualiser le devis</Btn>
        </section> : offer ? <DeliveryForm productId={product.id} offer={offer} busy={busy} setBusy={setBusy} /> :
          <p role="status">Vérification de la livraison en Guadeloupe…</p>}
      </DialogContent>
    </Dialog>
  );
}

export function DeliveryStatus({ orderId }) {
  const { data, issue, reload } = useDelivery(validId(orderId) ? '/orders/' + enc(orderId) : '');
  const order = data?.order_id === orderId ? data : null;
  return <section aria-label="Suivi de la livraison PRIMACOP" data-testid="primacop-delivery-tracking"
    className="mb-5 space-y-3 rounded-xl border border-white/15 bg-white/5 p-4 text-sm text-white [overflow-wrap:anywhere]">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><Package size={18} aria-hidden="true" />Suivi de la livraison PRIMACOP</h2>
      <Btn icon={RefreshCw} disabled={!issue && !data} onClick={reload}>Actualiser le suivi</Btn>
    </div>
    {issue || (data && !order) ? <p role="alert">{issue || 'Commande introuvable.'}</p> : order ? <>
      <p>Commande {order.order_id}</p>
      <div className="flex flex-wrap gap-2" role="status">
        <Tag>{paymentLabels[order.payment_status] || 'Paiement à confirmer'}</Tag>
        <Tag>{stages[order.status] || 'En attente de traitement'}</Tag>
      </div>
      {order.warehouse_received && <p>Arrivée en entrepôt confirmée. Acheminement final en attente.</p>}
      {order.parcels?.map((row, i) => <p key={i}>
        {row.carrier} · {row.tracking_number} · {stages[row.status] || 'Suivi à confirmer'}
      </p>)}
    </> : <p role="status">Consultation de votre commande…</p>}
  </section>;
}
