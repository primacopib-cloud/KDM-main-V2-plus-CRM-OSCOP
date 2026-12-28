import { Package } from 'lucide-react';
import { apiCall } from '../../services/http';

export const enc = (value) => encodeURIComponent(value);
export const variantKey = (row) => JSON.stringify([row.product_id, row.sku_id]);
export const isSimulation = (status) => status.mode === 'simulation';
export const request = (path, body, method) => apiCall('/admin/alibaba' + path, {
  method: method || (body === undefined ? 'GET' : 'POST'),
  headers: { 'X-Requested-With': 'XMLHttpRequest' },
  ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
});

export function money(value, currency = 'EUR') {
  if (value == null || value === '' || !Number.isFinite(Number(value))) return 'À confirmer';
  try {
    return Number(value).toLocaleString('fr-FR', { style: 'currency', currency });
  } catch {
    return 'Devise inconnue';
  }
}
export const cents = (value, currency) => money(value == null ? null : value / 100, currency);
export const date = (value) => value && Number.isFinite(Date.parse(value))
  ? new Date(value).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Guadeloupe' })
  : '—';

export function Card({ title, children, icon: Icon, action, className = '' }) {
  return (
    <section className={'min-w-0 space-y-4 rounded-2xl border border-white/15 bg-white/[0.045] p-4 sm:p-5 ' + className}>
      {title && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="flex min-w-0 items-center gap-2 text-base font-semibold">
            {Icon && <Icon aria-hidden="true" size={18} className="shrink-0 text-[#D9B35A]" />}
            {title}
          </h3>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Btn({ tone = 'normal', icon: Icon, children, ...rest }) {
  const tones = {
    gold: 'border-[#E5C478] bg-[#E5C478] text-[#29113F] hover:bg-[#F3D58D]',
    normal: 'border-white/20 bg-white/5 text-white hover:bg-white/10',
    alert: 'border-rose-300/50 bg-rose-300/10 text-rose-100 hover:bg-rose-300/20',
  };
  return (
    <button type="button" className={'inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border px-3 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ' + tones[tone]} {...rest}>
      {Icon && <Icon size={16} aria-hidden="true" className="shrink-0" />}
      {children}
    </button>
  );
}

export function Tag({ tone = 'neutral', children }) {
  const tones = {
    ok: 'bg-emerald-300/15 text-emerald-200',
    warn: 'bg-amber-300/15 text-amber-200',
    error: 'bg-rose-300/15 text-rose-200',
    neutral: 'bg-white/10 text-white/85',
  };
  return <span className={'inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-semibold ' + tones[tone]}>{children}</span>;
}

export function Field({ label, as: Control = 'input', children, ...props }) {
  return (
    <label className="block min-w-0 space-y-1.5">
      <span className="block text-xs font-medium text-white/80">{label}</span>
      <Control className="block w-full min-w-0 rounded-lg border border-white/20 bg-[#2D1647] px-3 py-2.5 text-sm text-white placeholder:text-white/50 focus:border-[#D9B35A] focus:outline-none disabled:opacity-60" {...props}>{children}</Control>
    </label>
  );
}

export function Tick({ children, ...props }) {
  return <label className="flex items-start gap-2 py-1 text-sm leading-5">
    <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-[#D9B35A]" {...props} />
    {children}
  </label>;
}

export function Photo({ item, simulation }) {
  const show = !simulation && /^https:\/\//.test(item.image || '') && item.media_ok !== false;
  return <div className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-white/10">
    {show ? <img alt="" src={item.image} loading="lazy" referrerPolicy="no-referrer" className="h-full w-full object-contain" />
      : <Package size={24} aria-hidden="true" className="text-white/60" />}
  </div>;
}

export function Stat({ label, children }) {
  return <div className="min-w-0">
    <p className="text-xs text-white/65">{label}</p>
    <div className="mt-1 text-sm font-semibold tabular-nums">{children ?? '—'}</div>
  </div>;
}
