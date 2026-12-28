import { useState } from 'react';
import { AlertCircle, Boxes, ClipboardList, ListChecks, Play, RefreshCw, ShieldCheck } from 'lucide-react';
import { Btn, Card, cents, date, enc, Field, isSimulation, request, Stat, Tag, Tick } from './Primitives';

const labels = {
  draft: 'Brouillon', checking: 'Vérification', sending: 'Envoi en cours', sent: 'Transmise',
  uncertain: 'Résultat incertain', blocked: 'Bloquée', rejected: 'Refusée', partial: 'Livraison partielle',
  delivered: 'Livrée', paid: 'Réglé', review: 'À vérifier', simulated: 'Simulé',
  manual_required: 'Règlement manuel requis', not_paid: 'Non réglé', unknown: 'Inconnu',
  shipped: 'Expédié', returned: 'Retourné', delayed: 'En retard', in_transit: 'En transit', pending: 'En attente',
};

const label = (code) => labels[code] || code || '—';
const issues = (lot) => Boolean(lot.incident) || ['blocked', 'uncertain', 'rejected'].includes(lot.status);
const matches = (search, ...words) => words.join(' ').toLowerCase().includes(search.trim().toLowerCase());

function Purchase({ lot, run, refresh, status, busy, ready }) {
  const [signature, setSignature] = useState('');
  const [open, setOpen] = useState(false);
  const production = status.mode === 'production' && lot.mode === 'production';
  const canSend = production && ready && status.publish && status.order_create && lot.status === 'draft' &&
    Number.isInteger(lot.quote?.freight_cents) && lot.quote.freight_cents >= 0 &&
    lot.payment_status === 'paid' && !issues(lot) && Date.parse(lot.quote?.expires_at) > Date.now();
  const canTrack = production && status.connected &&
    ['sent', 'partial', 'delivered', 'uncertain'].includes(lot.status);

  const act = (action) => run(async () => {
    setOpen(false);
    setSignature('');
    try {
      await request('/orders/' + enc(lot.id) + '/' + action, action === 'confirm' ? { reference: signature } : {});
    } finally {
      // Même une erreur réseau peut suivre une création distante.
      await refresh();
    }
    return 'État du lot actualisé. Contrôlez son historique.';
  });

  return (
    <Card title={lot.reference || lot.id} icon={Boxes}
      action={<Tag tone={issues(lot) ? 'error' : lot.status === 'delivered' ? 'ok' : 'neutral'}>{label(lot.status)}</Tag>}>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        <Stat label="Commande client">{lot.order_number || lot.order_id}</Stat>
        <Stat label="Fournisseur">{lot.supplier_id}</Stat>
        <Stat label="Destination">{lot.recipient} · {lot.destination}</Stat>
        <Stat label="Livraison">{lot.delivery_mode === 'groupage' ? 'Groupage' : 'Directe'} · {lot.quote?.days ?? '—'} j</Stat>
        <Stat label="Marchandises">{cents(lot.total_cents, lot.currency)}</Stat>
        <Stat label="Fret vérifié">{cents(lot.quote?.freight_cents)}</Stat>
        <Stat label="Transporteur et Incoterm">{lot.quote?.carrier || '—'} · {lot.quote?.incoterm || '—'}</Stat>
        <Stat label="Coût rendu">{cents(lot.total_eur_cents)}</Stat>
        <Stat label="Marge du lot">{cents(lot.margin_cents)}</Stat>
        <Stat label="Fin du devis">{date(lot.quote?.expires_at)}</Stat>
        <Stat label="Paiement client">{label(lot.payment_status)}</Stat>
        <Stat label="Paiement fournisseur">{label(lot.supplier_payment_status)}</Stat>
        <Stat label="Commande Alibaba">{lot.alibaba_order_id || '—'}</Stat>
        <Stat label="Dernière mise à jour">{date(lot.updated_at)}</Stat>
      </div>
      {lot.items?.map((row) => <div key={row.line_id} className="rounded-lg bg-white/5 px-3 py-2 text-sm">
        {row.quantity} × {row.sku} · Produit {row.alibaba_product_id} · Variante {row.variant_id}
      </div>)}
      {lot.warehouse_received && <p className="text-sm text-amber-100">Réception en entrepôt confirmée. Livraison au client à contrôler séparément.</p>}
      {issues(lot) && <p className="flex items-start gap-2 text-sm text-amber-100">
        <AlertCircle size={16} aria-hidden="true" className="shrink-0" />
        {lot.incident || 'Vérifiez le dossier avant toute nouvelle opération.'}
      </p>}
      {!!lot.parcels?.length && <ul className="space-y-2 border-t border-white/10 pt-3">
        {lot.parcels.map((p) => <li key={p.carrier + p.tracking_number} className="flex flex-wrap items-center gap-2 text-sm">
          {p.carrier} · {p.tracking_number}<Tag>{label(p.status)}</Tag>
        </li>)}
      </ul>}
      <details className="text-sm text-white/85">
        <summary className="cursor-pointer">Historique du lot</summary>
        {lot.history?.map((event, i) => <p key={i} className="mt-2">{date(event.at)} · {event.actor} · {label(event.status)} · {event.message}</p>)}
      </details>
      <div className="flex flex-wrap gap-2">
        {production && <Btn disabled={busy} onClick={() => act('reconcile')}>Recontrôler le paiement</Btn>}
        {canTrack && <Btn disabled={busy} icon={RefreshCw} onClick={() => act('track')}>Vérifier le suivi</Btn>}
        {canSend && !open && <Btn disabled={busy} icon={ShieldCheck} onClick={() => setOpen(true)}>Vérifier avant transmission</Btn>}
      </div>
      {canSend && open && <div className="space-y-3 rounded-xl border border-amber-200/50 bg-amber-200/5 p-4">
        <p>Cette commande engage PRIMACOP pour {cents(lot.total_cents, lot.currency)} de marchandises, plus {cents(lot.quote.freight_cents)} de fret.
          {' '}Coût rendu de {cents(lot.total_eur_cents)} et marge estimée de {cents(lot.margin_cents)}. Le règlement fournisseur reste manuel.</p>
        <Field label={'Pour confirmer ce lot, recopiez ' + lot.reference} autoComplete="off" value={signature}
          onChange={(e) => setSignature(e.target.value)} />
        <div className="flex flex-wrap gap-2">
          <Btn disabled={busy || !lot.reference || signature !== lot.reference} tone="alert"
            onClick={() => act('confirm')}>Confirmer et transmettre à Alibaba</Btn>
          <Btn onClick={() => { setOpen(false); setSignature(''); }}>Annuler</Btn>
        </div>
      </div>}
    </Card>
  );
}

export function Orders(props) {
  const { data, busy, status, run, refresh, ready } = props;
  const [search, setSearch] = useState('');
  const [incidents, setIncidents] = useState(false);
  const [orderId, setOrderId] = useState('');
  const filtered = data.items.filter((row) =>
    matches(search, row.reference, row.order_id, row.order_number, row.supplier_id, row.destination, row.alibaba_order_id) &&
    (!incidents || issues(row)));
  function prepare(e) {
    e.preventDefault();
    run(async () => {
      await request('/orders/prepare', { order_id: orderId.trim() });
      setOrderId('');
      setSearch('');
      setIncidents(false);
      await refresh();
      return 'Paiement vérifié. Contrôlez le brouillon avant toute transmission.';
    });
  }
  return <>
    <Card title="Achats auprès des fournisseurs" icon={ClipboardList}>
      {isSimulation(status) && <>
        <p className="text-sm text-white/80">Testez une livraison en deux colis et une interruption après envoi. Aucune commande réelle.</p>
        <Btn disabled={!ready || busy} tone="gold" icon={Play} onClick={() => run(async () => {
          await request('/orders/simulate', {});
          setSearch('');
          setIncidents(false);
          await refresh();
          return 'Parcours simulé. Le lot incertain reste bloqué pour éviter une seconde commande.';
        })}>Simuler deux scénarios</Btn>
      </>}
      {status.mode === 'production' && <form className="flex flex-wrap items-end gap-3" onSubmit={prepare}>
        <Field label="Identifiant de commande client" value={orderId} maxLength={100} required onChange={(e) => setOrderId(e.target.value)} />
        <Btn type="submit" disabled={!ready || busy || !status.order_create || !status.publish || !orderId.trim()} tone="gold">Préparer un brouillon d’achat</Btn>
      </form>}
      <div className="flex flex-wrap items-end gap-3 border-t border-white/10 pt-3">
        <div className="min-w-0 flex-auto">
          <Field label="Commande, fournisseur ou destination" type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Tick checked={incidents} onChange={(e) => setIncidents(e.target.checked)}>Incidents uniquement</Tick>
      </div>
      {!filtered.length && <p className="text-sm text-white/75">Aucun lot correspondant.</p>}
    </Card>
    {filtered.map((lot) => <Purchase key={lot.id + lot.updated_at} lot={lot} {...props} />)}
  </>;
}

export function Events({ data, navigate, busy }) {
  const [search, setSearch] = useState('');
  const filtered = data.items.filter((row) =>
    matches(search, row.action, row.actor, row.status, row.message, row.ref));
  return (
    <Card title="Journal des opérations" icon={ListChecks}
      action={<Btn disabled={busy} onClick={() => navigate('connection')}>Accéder au diagnostic</Btn>}>
      <Field label="Filtrer par auteur, action, résultat ou référence" type="search" value={search}
        onChange={(e) => setSearch(e.target.value)} />
      <p className="text-sm text-white/75">Heure de Guadeloupe. En cas d’incertitude sur un envoi, contrôlez son suivi avant toute reprise.</p>
      {!filtered.length && <p>Aucune opération à afficher.</p>}
      {filtered.map((row, i) => <article key={row.ref + i} className="grid items-start gap-3 border-t border-white/10 pt-4 sm:grid-cols-3">
        <div className="text-sm">
          <p className="font-semibold">{row.action}</p>
          <p className="text-white/75">{date(row.at)} · {row.actor}</p>
        </div>
        <p className="text-sm">{row.message}</p>
        <div><Tag>{row.status}</Tag><code className="mt-2 block text-xs text-white/75">{row.ref}</code></div>
      </article>)}
    </Card>
  );
}
