import { useState } from 'react';
import { ArrowRight, Calculator, Receipt, Truck } from 'lucide-react';
import { Selector } from './Products';
import { Btn, Card, cents, date, enc, Field, isSimulation, money, request, Stat, Tag, Tick } from './Primitives';

const costs = [
  ['freight', 'Transport et préacheminement'], ['insurance', 'Assurance'],
  ['duties', 'Droits de douane'], ['octroi', 'Octrois de mer'],
  ['handling', 'Contrôle, groupage et transit'], ['last_mile', 'Distribution locale'],
  ['other', 'Taxes non récupérables et autres frais'],
];
const rates = [['percent', 'Objectif (%)'], ['min_margin', 'Taux de marque minimal (%)'], ['vat_percent', 'TVA de vente (%)']];
const numeric = ['quantity', 'days', 'rate', ...costs.map(([name]) => name), ...rates.map(([name]) => name)];
const fieldNames = [...numeric, 'delivery_mode', 'postal_code', 'price_type', 'fx_source', 'warehouse', 'incoterm', 'carrier', 'carrier_code', 'reference'];
const example = {
  fx_source: 'Cours fictif', rate: 1, freight: 5.5, insurance: 0, duties: 1.5, octroi: 2,
  handling: 1, last_mile: 2, other: 0, percent: 25, min_margin: 10, vat_percent: 8.5,
  incoterm: 'DAP', carrier_code: 'SIM', carrier: 'Transport simulé', reference: 'SIM-97139', days: 12,
};
const routes = { direct: 'Livraison directe', groupage: 'Groupage en Chine' };

function initial(row, status) {
  const multiple = row.multiple || 1;
  const values = {
    delivery_mode: 'direct', postal_code: '97139', price_type: 'margin',
    quantity: Math.ceil((row.moq || 1) / multiple) * multiple,
    ...(isSimulation(status) ? example : {}),
    ...(row.currency === 'EUR' ? { rate: 1, fx_source: 'EUR' } : {}),
  };
  fieldNames.forEach((key) => {
    if (row.quote?.[key] != null) values[key] = row.quote[key];
  });
  return { ...values, validated: false };
}

function Pricing({ row, run, refresh, status, busy, ready, navigate }) {
  const [values, setValues] = useState(() => initial(row, status));
  const [estimation, setEstimation] = useState(null);
  const [results, setResults] = useState(() => row.quote ? { [row.quote.delivery_mode]: row.quote } : {});
  const [dirty, setDirty] = useState(false);
  const base = '/drafts/' + enc(row.id);
  const simulated = isSimulation(status);
  const locked = ['published', 'publishing'].includes(row.status);
  const bound = (key) => ({
    required: true,
    value: values[key] ?? '',
    onChange: (event) => {
      const current = event.target.value;
      if (['quantity', 'postal_code', 'delivery_mode'].includes(key)) setEstimation(null);
      setValues((prev) => ({
        ...prev, [key]: current, validated: false,
        ...(key === 'delivery_mode' && !simulated ? { freight: '', carrier: '', carrier_code: '', days: '', reference: '' } : {}),
      }));
      setDirty(true);
    },
  });
  const estimate = () => run(async () => {
    setEstimation(null);
    const quote = await request(base + '/freight', { postal_code: values.postal_code, quantity: Number(values.quantity) });
    setEstimation(quote);
  });
  const save = (event) => {
    event.preventDefault();
    run(async () => {
      const form = Object.fromEntries(fieldNames.map((name) =>
        [name, numeric.includes(name) ? Number(values[name]) : String(values[name] ?? '').trim()]));
      if (form.delivery_mode !== 'groupage') form.warehouse = '';
      const { quote } = await request(base + '/quote', { ...form, validated: values.validated, all_included: values.validated });
      setResults((old) => ({ ...old, [quote.delivery_mode]: quote }));
      setValues((v) => ({ ...v, validated: false }));
      setDirty(false);
      await refresh();
      return 'Prix recalculé. Le dernier devis enregistré est retenu pour cette variante.';
    });
  };
  const groupage = values.delivery_mode === 'groupage';
  return (
    <div className="grid items-start gap-4 xl:grid-cols-3">
      <form className="min-w-0 space-y-4 xl:col-span-2" onSubmit={save}>
        {locked && <p className="text-sm text-amber-100">Suspendez la vente dans Importations avant de recalculer le devis.</p>}
        <fieldset className="min-w-0 space-y-4" disabled={locked || busy || !ready}>
        <Card title="Trajet et acheminement" icon={Truck}>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Mode de livraison" as="select" {...bound('delivery_mode')}>
              {Object.entries(routes).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
            </Field>
            <Field label="Quantité du devis" type="number" step="1" min={row.moq || 1} max={Math.min(row.stock ?? 10000, 10000)} {...bound('quantity')} />
            <Field label="Code postal en Guadeloupe" inputMode="numeric" pattern="971[0-9]{2}" {...bound('postal_code')} />
          </div>
          {groupage ? <>
            <Field label="Entrepôt de groupage vérifié" placeholder="Nom de l’entrepôt et référence de réception" {...bound('warehouse')} />
            <p className="text-sm text-white/75">Vérifiez la réception en Chine et le trajet jusqu’en Guadeloupe. Aucun logisticien n’est sélectionné automatiquement.</p>
          </> : <>
            <Btn disabled={busy || !ready || !/^971\d{2}$/.test(values.postal_code) || !Number(values.quantity)} onClick={estimate}>
              Estimer le fret direct
            </Btn>
            {estimation && <div className="space-y-2 rounded-xl bg-black/15 p-3 text-sm" role="status">
              <p>{estimation.message || 'Estimation à confirmer auprès du transporteur.'}</p>
              {estimation.options?.map((option, i) => <p key={i}>
                {option.label} · {money(option.amount, option.currency)} · {option.days ?? '—'} j · {option.carrier_code || 'Sans code'} · {option.incoterm || 'Incoterm à préciser'}
              </p>)}
            </div>}
          </>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Transporteur (libellé public)" {...bound('carrier')} />
            <Field label="Code transporteur Alibaba" {...bound('carrier_code')} required={status.mode === 'production'} />
            <Field label="Délai total en jours" type="number" min="1" max="365" step="1" {...bound('days')} />
            <Field label="Incoterm" placeholder="Ex. DAP" {...bound('incoterm')} />
            <Field label="Référence du devis daté" {...bound('reference')} />
          </div>
        </Card>
        <Card title="Coût rendu en Guadeloupe" icon={Calculator}>
          <p className="text-sm text-white/75">Renseignez le total par poste pour le lot. Saisissez 0 pour un montant inclus ou nul confirmé. Excluez la TVA récupérable.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={'Cours en EUR pour 1 ' + row.currency} type="number" min="0.00000001" step="any"
              readOnly={row.currency === 'EUR'} {...bound('rate')} />
            <Field label="Source et date du cours" {...bound('fx_source')} />
            {costs.map(([id, label]) => <Field key={id} label={label + ' (€)'} type="number" min="0" step="0.01" {...bound(id)} />)}
          </div>
        </Card>
        <Card title="Prix de vente" icon={Receipt}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Méthode" as="select" {...bound('price_type')}>
              <option value="margin">Taux de marque sur la vente</option>
              <option value="markup">Majoration sur le coût</option>
            </Field>
            {rates.map(([id, label]) => <Field key={id} label={label} type="number" min="0" step="0.01"
              max={id === 'percent' && values.price_type === 'markup' ? undefined : (id === 'vat_percent' ? 100 : 99.99)}
              {...bound(id)} />)}
          </div>
          <Tick required checked={values.validated} onChange={(e) => setValues({ ...values, validated: e.target.checked })}>
            {simulated ? 'Valider les hypothèses pour cette simulation uniquement.' :
              'J’ai vérifié la destination, les deux trajets si nécessaire, les coûts, le change et les taxes. Je confirme que le client ne devra rien payer à réception.'}
          </Tick>
          <Btn type="submit" tone="gold" disabled={busy || !ready || !values.validated}>Calculer et enregistrer le devis</Btn>
        </Card>
        </fieldset>
      </form>
      <aside className="min-w-0 space-y-4">
        <Card title="Variante sélectionnée">
          <Stat label={row.sku_id}>{row.title_fr || row.title}</Stat>
          <Stat label="Achat par unité">{money(row.price, row.currency)}</Stat>
          <Stat label="Quantité minimale">{row.moq} {row.unit}</Stat>
          <Stat label="Multiple de commande">{row.multiple || 'À vérifier'}</Stat>
          <Stat label="Stock fournisseur">{row.stock ?? 'À vérifier'}</Stat>
          {simulated && <Tag tone="warn">Montants d’exemple</Tag>}
        </Card>
        {Object.values(results).map((quote) => <Card title={routes[quote.delivery_mode]} key={quote.delivery_mode}>
          <Tag tone={row.quote?.delivery_mode === quote.delivery_mode ? 'ok' : 'neutral'}>
            {row.quote?.delivery_mode === quote.delivery_mode ? 'Dernier devis' : 'Comparaison uniquement'}
          </Tag>
          <Stat label="Quantité / destination">{quote.quantity} · {quote.postal_code}</Stat>
          <Stat label="Marchandises">{cents(quote.total_cents, quote.currency)}</Stat>
          <Stat label="Coût du lot">{cents(quote.total_eur_cents)}</Stat>
          <Stat label="Coût unitaire">{cents(quote.total_eur_cents / quote.quantity)}</Stat>
          <Stat label="Vente HT par unité"><span className="text-2xl text-[#E5C478]">{cents(quote.unit_price_cents)}</span></Stat>
          <Stat label="Marge du lot">{cents(quote.margin_cents)}</Stat>
          {quote.subtotal_ht_cents > 0 && <Stat label="Taux de marque réalisé">
            {(quote.margin_cents / quote.subtotal_ht_cents).toLocaleString('fr-FR', { style: 'percent', maximumFractionDigits: 2 })}
          </Stat>}
          <Stat label="TVA de vente">{cents(quote.tax_cents)}</Stat>
          <Stat label="Total TTC du lot">{cents(quote.total_ttc_cents)}</Stat>
          <Stat label="Validité en Guadeloupe">{date(quote.expires_at)}</Stat>
          <p className="text-sm text-white/75">{quote.carrier} · {quote.days} j · {quote.incoterm}</p>
        </Card>)}
        {dirty && <p className="text-sm text-amber-100">Modifications en attente. Seul le dernier devis enregistré sera appliqué.</p>}
        <Btn icon={ArrowRight} disabled={busy} onClick={() => navigate('drafts', row.id)}>Retour à la fiche</Btn>
      </aside>
    </div>
  );
}

export function Logistics(props) {
  const { data, selected, navigate, busy } = props;
  const [active, setActive] = useState(selected);
  const row = data.items.find((item) => item.id === active) || data.items[0];
  return <>
    <Card title="Devis de livraison">
      {row ? <Selector items={data.items} value={row.id} onChange={setActive} /> :
        <Btn disabled={busy} onClick={() => navigate('source')}>Importer une première variante</Btn>}
    </Card>
    {row && <Pricing key={row.id} row={row} {...props} />}
  </>;
}
