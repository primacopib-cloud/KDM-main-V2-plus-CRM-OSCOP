import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, Boxes, ClipboardList, CreditCard, ExternalLink, KeyRound, ListChecks, Lock, PackageSearch, Pause, Play, RefreshCw, ShieldCheck, Truck, Unplug } from 'lucide-react';
import { Btn, Card, date, isSimulation, request, Stat, Tag } from './Primitives';
import { Drafts, Source } from './Products';
import { Logistics } from './Logistics';
import { Events, Orders } from './Operations';

const navigation = [
  ['connection', 'Connexion', KeyRound], ['source', 'Sourcing', PackageSearch],
  ['drafts', 'Importations', Boxes], ['quotes', 'Prix et logistique', Truck],
  ['orders', 'Commandes et suivi', ClipboardList], ['events', 'Journal', ListChecks],
];
const resources = { drafts: '/drafts', quotes: '/drafts', events: '/events', orders: '/orders' };
const modes = { simulation: 'Simulation', lecture: 'Lecture seule', production: 'Production' };

function Connection({ status, run, refresh, ready, busy }) {
  const simulated = isSimulation(status);
  const connect = () => run(async () => {
    const data = await request('/connect', {});
    const url = new URL(data.url);
    if (url.origin !== 'https://openapi-auth.alibaba.com' || url.pathname !== '/oauth/authorize') {
      throw new Error('Adresse d’autorisation refusée. Vérifiez la configuration du serveur.');
    }
    window.location.assign(url.toString());
  });
  const action = (path, message) => run(async () => {
    await request(path, {});
    await refresh();
    return message;
  });
  const account = status.pending_account || status.account;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-5">
        <Card title="Compte acheteur" icon={ShieldCheck} className="lg:col-span-3">
          <div className="grid gap-4 sm:grid-cols-2">
            <Stat label="Application">
              PRIMACOP INTERNATIONAL BUSINESS
              <span className="block font-normal text-white/75">{status.app_status || 'Statut à vérifier dans App Overview'}</span>
            </Stat>
            <Stat label="Liaison Alibaba">
              {simulated ? 'Données fictives' : status.pending ? 'Compte à confirmer' :
                status.connected ? 'Compte lié' : status.reconnect_required ? 'Reconnexion requise' : 'Connexion requise'}
              {account && <span className="block font-normal text-white/75">{account}</span>}
              {status.expires_at && <span className="block font-normal text-white/75">Échéance de l’accès · {date(status.expires_at)}</span>}
            </Stat>
            <Stat label="Vendeur et facturation">KDMARCHÉ / PRIMACOP</Stat>
            <Stat label="Dernière synchronisation">{date(status.last_sync)}</Stat>
          </div>
          {simulated ? (
            <p className="text-sm text-white/75">Les données de démonstration sont isolées du catalogue public. Aucune connexion externe.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {status.pending && <Btn tone="gold" disabled={busy || status.paused || !account}
                onClick={() => {
                  if (window.confirm('Confirmer le rattachement de ' + account + ' à PRIMACOP ?')) {
                    action('/confirm-account', 'Rattachement confirmé.');
                  }
                }}>Confirmer ce compte</Btn>}
              {!status.pending && <Btn icon={ExternalLink} tone="gold" disabled={busy || status.paused || status.configured === false}
                onClick={connect}>{status.connected || status.reconnect_required ? 'Renouveler l’autorisation' : 'Connecter PRIMACOP'}</Btn>}
              {(status.connected || status.pending) && <Btn icon={Unplug} disabled={busy}
                onClick={() => {
                  if (window.confirm('Déconnecter PRIMACOP et supprimer les jetons locaux ?')) {
                    action('/disconnect', 'Compte déconnecté. Pour révoquer également l’accès chez Alibaba, utilisez Auth Management.');
                  }
                }}>Déconnecter</Btn>}
            </div>
          )}
          {!simulated && <details className="text-sm text-white/80">
            <summary className="cursor-pointer">Adresse de retour à enregistrer</summary>
            <code className="mt-2 block select-all rounded-lg bg-black/20 p-3 text-xs">{status.redirect_uri || 'À configurer sur le serveur'}</code>
            <p className="mt-2">Dans Alibaba, vérifiez le champ Callback URL de l’application avant la connexion. Le secret reste sur le serveur.</p>
          </details>}
        </Card>
        <Card title="Autorisations commerciales" icon={CreditCard} className="lg:col-span-2">
          {[['Publication en ligne', status.publish], ['Transmission de commandes', status.order_create]].map(([label, flag]) => {
            const on = flag && ready && status.mode === 'production';
            return <div key={label} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              {label}<Tag tone={on ? 'ok' : 'neutral'}>{on ? 'Sur confirmation' : 'Désactivée'}</Tag>
            </div>;
          })}
          <p className="border-t border-white/10 pt-3 text-sm text-white/75">Le titulaire règle les fournisseurs manuellement sur Alibaba. Aucun débit automatique.</p>
        </Card>
      </div>
      <Card title="Diagnostic des API" icon={ListChecks}
        action={<Btn tone="gold" disabled={!ready || busy} onClick={() => action('/diagnose', 'Diagnostic actualisé.')}>
          {simulated ? 'Simuler le diagnostic' : 'Vérifier les accès'}
        </Btn>}>
        {!status.checks?.length && <p className="text-sm text-white/70">Aucune méthode vérifiée. Le diagnostic utilise uniquement des opérations de lecture.</p>}
        {status.checks?.map((check, i) => <div key={check.path + i} className="grid items-start gap-2 border-t border-white/10 pt-3 sm:grid-cols-3">
          <code className="text-xs">{check.path}</code>
          <div className="text-sm">{check.status} · {date(check.at)}</div>
          <p className="text-sm text-white/75">{check.message}</p>
        </div>)}
      </Card>
    </div>
  );
}

export default function PrimacopPanel() {
  const [status, setStatus] = useState(null);
  const [section, setSection] = useState('connection');
  const [selected, setSelected] = useState('');
  const [content, setContent] = useState(null);
  const [notice, setNotice] = useState(() => new URLSearchParams(window.location.search).get('oauth') === 'error'
    ? { error: true, text: 'Alibaba n’a pas confirmé la liaison. Vérifiez l’adresse de retour avant de réessayer.' } : null);
  const [busy, setBusy] = useState(false);
  const active = useRef(false);
  const mounted = useRef(false);
  const alert = useRef(null);

  const refresh = useCallback(async (next = section) => {
    const actual = await request('/status');
    if (!mounted.current) return;
    setStatus(actual);
    if (actual.enabled && resources[next]) {
      const updated = await request(resources[next]);
      if (mounted.current) setContent(updated);
    }
  }, [section]);

  const run = useCallback(async (fn, preserve = false) => {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    if (!preserve) setNotice(null);
    try {
      const message = await fn();
      if (message && mounted.current) setNotice({ text: message });
    } catch (error) {
      if (!mounted.current) return;
      const text = error instanceof TypeError || error instanceof SyntaxError
        ? 'Réponse du serveur indisponible. Vérifiez le journal avant de relancer une action.'
        : error.message || 'Impossible de terminer cette action.';
      setNotice({ error: true, text });
    } finally {
      active.current = false;
      if (mounted.current) setBusy(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    run(async () => {
      const data = await request('/status');
      if (mounted.current) setStatus(data);
    }, true);
    return () => { mounted.current = false; };
  }, [run]);

  useEffect(() => {
    if (notice && alert.current && alert.current.getBoundingClientRect().top < 0) {
      alert.current.scrollIntoView({ block: 'center' });
    }
  }, [notice]);

  function navigate(next, draft = '') {
    if (busy) return;
    setSection(next);
    setSelected(draft);
    setContent(null);
    run(() => refresh(next));
  }

  const enabled = status?.enabled === true && Object.hasOwn(modes, status.mode);
  const ready = enabled && !status.paused && (isSimulation(status) || (status.connected && !status.pending));
  const controls = { status, ready, run, refresh, busy, navigate, selected, data: content };
  const Panel = { connection: Connection, source: Source, drafts: Drafts, quotes: Logistics, orders: Orders, events: Events }[section];

  return (
    <section aria-label="Alibaba PRIMACOP" data-testid="primacop-module" className="space-y-5 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-[.15em] text-[#E5C478]">KDMARCHÉ · Achats internationaux</p>
          <h2 className="text-2xl font-semibold">Alibaba PRIMACOP</h2>
        </div>
        <div className="flex flex-wrap gap-2">
          <Btn icon={RefreshCw} disabled={busy} onClick={() => run(() => refresh())}>Actualiser</Btn>
          {enabled && <Btn icon={status.paused ? Play : Pause} tone={status.paused ? 'gold' : 'alert'} disabled={busy}
            onClick={() => {
              if (status.paused && !window.confirm('Réactiver le module PRIMACOP ? Les achats en attente devront être vérifiés.')) return;
              run(async () => {
                await request('/pause', { paused: !status.paused });
                await refresh();
              });
            }}>{status.paused ? 'Réactiver' : 'Suspendre le module'}</Btn>}
        </div>
      </div>

      {enabled && <div className="sticky top-0 z-10 flex flex-wrap items-center gap-2 rounded-xl border border-white/15 bg-[#30164D] p-3 shadow-lg">
        <Tag tone={status.mode === 'production' ? 'warn' : 'ok'}>{modes[status.mode]}</Tag>
        <span className="text-xs text-white/80">{status.paused ? 'Module suspendu' :
          isSimulation(status) ? 'Essais locaux sans engagement' : status.mode === 'lecture' ? 'Consultation et devis uniquement' :
            'Contrôlez chaque achat avant transmission'}</span>
        {busy && <span role="status" className="ml-auto text-xs">Traitement en cours…</span>}
      </div>}

      {notice && <div ref={alert} role={notice.error ? 'alert' : 'status'} className={'rounded-xl border p-3 text-sm ' + (notice.error
        ? 'border-rose-300/40 bg-rose-300/10 text-rose-100' : 'border-emerald-300/40 bg-emerald-300/10 text-emerald-100')}>{notice.text}</div>}
      {status?.issues?.map((issue) => <p key={issue} className="flex items-start gap-2 text-sm text-amber-200">
        <AlertCircle size={16} aria-hidden="true" className="shrink-0" />{issue}</p>)}
      {!status && busy && <p role="status">Vérification du connecteur…</p>}
      {status && !enabled && <Card title="Connecteur désactivé" icon={Lock}>
        <p className="text-sm text-white/75">Aucun échange avec Alibaba. Vérifiez la configuration privée du serveur pour activer le mode simulation.</p>
      </Card>}
      {enabled && <>
        <nav className="grid grid-cols-2 gap-1 rounded-xl bg-black/15 p-1 sm:grid-cols-3 xl:grid-cols-6" aria-label="Sections Alibaba">
          {navigation.map(([value, name, Icon]) => <button key={value} type="button" disabled={busy}
            aria-current={section === value ? 'page' : undefined}
            className={'flex min-h-11 items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium disabled:cursor-wait ' +
              (section === value ? 'bg-[#E5C478] text-[#271038]' : 'text-white/85 hover:bg-white/10')}
            onClick={() => navigate(value)}><Icon aria-hidden="true" size={16} className="shrink-0" />{name}</button>)}
        </nav>
        {(!resources[section] || content) && <Panel key={status.mode + '-' + status.account} {...controls} />}
      </>}
    </section>
  );
}
