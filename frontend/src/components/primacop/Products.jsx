import { useState } from 'react';
import { ArrowRight, Download, FileCheck, PackageSearch, RefreshCw, Search, Truck } from 'lucide-react';
import { Btn, Card, cents, date, enc, Field, isSimulation, money, Photo, request, Stat, Tag, Tick, variantKey } from './Primitives';

const stockText = (item) => item.stock == null ? 'Stock inconnu'
  : Number(item.stock) > 0 ? item.stock + ' en stock' : 'Indisponible';

function Tiers({ item }) {
  return <div className="space-y-1 text-xs text-white/80">
    <p>Multiple de commande · {item.multiple || 'À vérifier'}</p>
    {item.tiers?.map((t, i) => <p key={i}>
      {t.max ? t.min + ' à ' + t.max : 'Dès ' + t.min} {item.unit} · {money(t.price, t.currency)} par unité
    </p>)}
  </div>;
}

export function Source({ run, busy, ready, navigate, status }) {
  const [query, setQuery] = useState('');
  const [data, setData] = useState(null);
  const [chosen, setChosen] = useState([]);
  const [filters, setFilters] = useState({});
  const [imported, setImported] = useState(0);

  const search = (index = 0) => run(async () => {
    const term = query.trim();
    const results = await request('/search?q=' + enc(term) + '&index=' + index);
    setData({ ...results, index, term });
    setChosen([]);
    setImported(0);
    setFilters({});
  });
  const criteria = (name) => ({
    value: filters[name] || '',
    onChange: (event) => {
      setChosen([]);
      setFilters({ ...filters, [name]: event.target.value });
    },
  });
  const items = (data?.items || []).filter((item) =>
    (!filters.supplier || (item.supplier || '').toLowerCase().includes(filters.supplier.toLowerCase())) &&
    (!filters.moq || (item.moq != null && item.moq <= Number(filters.moq))) &&
    (!filters.price || (item.price != null && item.price <= Number(filters.price))) &&
    (!filters.currency || item.currency === filters.currency));
  const currencies = Array.from(new Set(data?.items?.map((row) => row.currency).filter(Boolean)));
  const selected = items.filter((item) => chosen.includes(variantKey(item)));
  const doImport = () => run(async () => {
    const rows = selected.map(({ product_id, sku_id }) => ({ product_id, sku_id }));
    await request('/import', { items: rows });
    setImported(rows.length);
    setChosen([]);
    return 'Importation terminée. Vérifiez les fiches et les devis avant publication.';
  });

  if (!ready) return <Card title="Recherche indisponible">Vérifiez la liaison et la suspension du module dans Connexion.</Card>;
  return (
    <>
      <Card title="Rechercher sur Alibaba.com" icon={PackageSearch}>
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); search(); }}>
          <div className="min-w-0 flex-auto">
            <Field label="Mots-clés ou identifiant produit" type="search" maxLength={120}
              placeholder="Laissez vide pour les premières références internationales"
              value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <Btn type="submit" icon={Search} tone="gold" disabled={busy}>Rechercher</Btn>
        </form>
        <p className="text-sm text-white/75">Destination pilote • Guadeloupe. Vérifiez le fret par variante dans Prix et logistique avant toute mise en vente.</p>
        {isSimulation(status) && <Tag tone="warn">Catalogue fictif</Tag>}
      </Card>
      {data && <Card title={'Résultats · page ' + (data.index + 1)}
        action={<Tag>{items.length} variante(s) affichée(s)</Tag>}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Filtrer par fournisseur" {...criteria('supplier')} />
          <Field label="Minimum de commande maximal" type="number" min="1" {...criteria('moq')} />
          <Field label="Prix plafond par unité" type="number" min="0" step="any" {...criteria('price')} />
          <Field label="Devise de la page" as="select" {...criteria('currency')}>
            <option value="">Toutes les devises</option>
            {currencies.map((currency) => <option key={currency}>{currency}</option>)}
          </Field>
        </div>
        {items.length > 0 ? <div className="flex flex-wrap items-center justify-between gap-3">
          <Tick checked={selected.length === items.length}
            onChange={(e) => setChosen(e.target.checked ? items.map(variantKey) : [])}>Tout sélectionner sur cette page</Tick>
          <Btn tone="gold" icon={Download} disabled={busy || !selected.length || selected.length > 25} onClick={doImport}>
            {selected.length > 25 ? 'Maximum de 25 variantes par lot' : 'Importer en brouillon (' + selected.length + ')'}
          </Btn>
        </div> : <p>Aucune variante pour cette sélection. Essayez un autre filtre ou identifiant.</p>}
        {imported > 0 && <Btn icon={ArrowRight} disabled={busy} onClick={() => navigate('drafts')}>Ouvrir les importations</Btn>}
        {items.map((item) => {
          const key = variantKey(item);
          return <div key={key} className="grid gap-3 border-t border-white/10 pt-4 lg:grid-cols-2">
            <div className="flex min-w-0 gap-3">
              <Photo item={item} simulation={isSimulation(status)} />
              <div className="min-w-0">
                <Tick checked={chosen.includes(key)} onChange={(e) => setChosen(e.target.checked ? [...chosen, key] : chosen.filter((k) => k !== key))}>
                  <span className="font-semibold">{item.title || item.product_id}</span>
                </Tick>
                <p className="text-xs text-white/70">{item.supplier || 'Fournisseur à confirmer'} · {item.product_id}</p>
                <p className="mt-1 text-xs text-white/70">{item.label || 'Variante'} · {item.sku_id || 'Sans référence'}</p>
                <details className="mt-2 text-sm"><summary className="cursor-pointer text-[#E5C478]">Fiche d’origine</summary>
                  <p className="mt-2 whitespace-pre-line">{item.description || 'Description indisponible'}</p>
                  <p className="mt-2 text-xs text-white/70">Poids {item.weight_kg ?? '—'} kg · Délai {item.days ?? '—'} j · Lecture {date(item.updated_at)}</p>
                  <Tiers item={item} />
                </details>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Stat label={'Prix / ' + (item.unit || 'unité non renseignée')}>{money(item.price, item.currency)}</Stat>
              <Stat label="Minimum">{item.moq} {item.unit}</Stat>
              <Stat label="Disponibilité">{stockText(item)}</Stat>
            </div>
          </div>;
        })}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Btn disabled={busy || !data.index || query.trim() !== data.term} onClick={() => search(data.index - 1)}>Page précédente</Btn>
          <Btn disabled={busy || !data.items.length || query.trim() !== data.term || data.has_more === false ||
            (data.total != null && data.total <= (data.index + 1) * 5)}
            onClick={() => search(data.index + 1)}>Page suivante</Btn>
        </div>
      </Card>}
    </>
  );
}

export function Selector({ items, value, onChange, label = 'Variante importée' }) {
  return <Field as="select" label={label} value={value} onChange={(e) => onChange(e.target.value)}>
    {items.map((r) => <option key={r.id} value={r.id}>{r.title_fr || r.title} · {r.sku_id}</option>)}
  </Field>;
}

function Editor({ row, categories, busy, ready, refresh, run, status, navigate }) {
  const [changes, setChanges] = useState({});
  const dirty = Object.keys(changes).length > 0;
  const form = { ...row, ...changes };
  const path = '/drafts/' + enc(row.id);
  const change = (key) => (e) => {
    const value = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
    setChanges({ ...changes, [key]: value });
  };
  const save = (e) => {
    e.preventDefault();
    run(async () => {
      const fields = ['title_fr', 'description_fr', 'category_id', 'media_ok', 'rights_ok', 'compliance_ok', 'regulated', 'documents_ok', 'image'];
      const patch = Object.fromEntries(fields.map((key) =>
        [key, form[key] ?? (key.endsWith('_ok') || key === 'regulated' ? false : '')]));
      await request(path, patch, 'PATCH');
      await refresh();
      setChanges({});
      return 'Fiche enregistrée.';
    });
  };
  const simulator = isSimulation(status);
  const locked = ['published', 'publishing'].includes(row.status);
  const publishable = !locked && ready && (simulator || (status.mode === 'production' && status.publish &&
    row.quote?.all_included && row.quote?.carrier_code));
  const reviewed = row.title_fr && row.category_id && row.rights_ok && row.compliance_ok &&
    (!row.regulated || row.documents_ok) && (!row.image || row.media_ok);
  const publish = () => {
    if (!simulator && !window.confirm('Publier cette variante pour KDMARCHÉ au prix HT de ' + cents(row.quote.unit_price_cents) + ' ?')) return;
    run(async () => {
      await request(path + '/publish', {});
      await refresh();
      return simulator ? 'Publication privée simulée.' : 'Variante publiée.';
    });
  };
  return <div className="grid gap-4 lg:grid-cols-3">
    <Card title="Source Alibaba" className="lg:col-span-1">
      <Photo item={row} simulation={simulator} />
      <p className="font-semibold">{row.title}</p>
      <p className="max-h-48 overflow-auto whitespace-pre-line text-sm text-white/75">{row.description}</p>
      <Stat label="Fournisseur">{row.supplier}</Stat>
      <Stat label="Produit / variante">{row.product_id} / {row.sku_id}</Stat>
      <Stat label="Coût fournisseur">{money(row.price, row.currency)} par {row.unit || 'unité'}</Stat>
      <Tiers item={row} />
      <Stat label="Stock fournisseur">{stockText(row)} · {date(row.updated_at)}</Stat>
      {row.stock_until && <Stat label="Stock valable jusqu’au">{date(row.stock_until)}</Stat>}
      <Stat label="Dernier prix de vente HT">{row.quote ? cents(row.quote.unit_price_cents) : 'Devis à établir'}</Stat>
    </Card>
    <Card title="Fiche KDMARCHÉ" icon={FileCheck} className="lg:col-span-2"
      action={<Tag>{{ draft: 'Brouillon privé', published: simulator ? 'Publication privée simulée' : 'Publiée', suspended: 'Suspendue', simulated: 'Simulation' }[row.status] || row.status}</Tag>}>
      <form className="space-y-4" onSubmit={save}>
        {locked && <p className="text-sm text-amber-100">Suspendez la vente avant de modifier cette fiche ou son devis.</p>}
        {!simulator && row.quote && !row.quote.all_included && <p className="text-sm text-amber-100">
          Revalidez le devis sans solde à réception avant de publier.
        </p>}
        <fieldset className="min-w-0 space-y-4" disabled={locked || busy || !ready}>
        <Field label="Titre français" required maxLength={220} value={form.title_fr || ''} onChange={change('title_fr')} />
        <Field label="Description française" as="textarea" maxLength={8000} rows={4} value={form.description_fr || ''} onChange={change('description_fr')} />
        <Field as="select" label="Catégorie" value={form.category_id || ''} onChange={change('category_id')}>
          <option value="">Sélectionner une catégorie</option>
          {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
        </Field>
        <Field label="Adresse HTTPS du visuel autorisé" type="url" maxLength={2000} pattern="https://.*" value={form.image || ''} onChange={change('image')} />
        <div>
          {[
            ['rights_ok', 'Droits de reprise du contenu vérifiés'],
            ['media_ok', 'Utilisation du visuel autorisée'],
            ['compliance_ok', 'Conformité du produit et importation vérifiées'],
            ['regulated', 'Produit alimentaire ou réglementé'],
            ...(form.regulated ? [['documents_ok', 'Pièces justificatives contrôlées']] : []),
          ].map(([id, label]) => <Tick key={id} checked={Boolean(form[id])} onChange={change(id)}>{label}</Tick>)}
        </div>
        </fieldset>
        <div className="flex flex-wrap gap-2">
          <Btn type="submit" tone="gold" disabled={busy || !dirty || !ready}>Enregistrer</Btn>
          <Btn icon={Truck} disabled={busy || dirty} onClick={() => navigate('quotes', row.id)}>Prix et logistique</Btn>
          <Btn disabled={busy || dirty || !publishable || !reviewed || !row.quote} onClick={publish}>
            {simulator ? 'Simuler la publication' : 'Publier la variante'}
          </Btn>
          <Btn tone="alert" disabled={busy || dirty || !locked || status.mode === 'lecture'}
            onClick={() => run(async () => {
              await request(path + '/suspend', {});
              await refresh();
              return 'Variante suspendue.';
            })}>Suspendre la vente</Btn>
        </div>
        <p className="text-xs text-white/75">{dirty ? 'Enregistrez les modifications avant de changer de fiche.' :
          'Publication soumise à une validation des droits, de la conformité, du stock et du devis.'}</p>
      </form>
    </Card>
  </div>;
}

export function Drafts(props) {
  const { busy, ready, run, refresh, data, selected, navigate } = props;
  const [active, setActive] = useState(selected);
  const row = data.items.find((item) => item.id === active) || data.items[0];
  return <>
    <Card title="Importations PRIMACOP" icon={Download} action={<Btn icon={RefreshCw} disabled={busy || !ready}
      onClick={() => run(async () => {
        await request('/sync', {});
        await refresh();
        return 'Synchronisation terminée. Consultez le journal pour les détails.';
      })}>Synchroniser</Btn>}>
      {row ? <Selector items={data.items} value={row.id} onChange={setActive} /> :
        <Btn disabled={busy} onClick={() => navigate('source')}>Rechercher un produit</Btn>}
    </Card>
    {row && <Editor key={row.id} {...props} row={row} categories={data.categories || []} />}
  </>;
}
