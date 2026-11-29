import { useEffect, useState } from 'react';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Eye, Video } from 'lucide-react';
import { API, getAuthHeaders } from '../../services/http';

export const ShopViewsChart = () => {
  const [data, setData] = useState(null);

  useEffect(() => {
    fetch(`${API}/detaillant/views/stats`, { headers: getAuthHeaders() })
      .then((r) => (r.ok ? r.json() : { series: [] }))
      .then(setData)
      .catch(() => setData({ series: [] }));
  }, []);

  if (!data) return null;
  const series = (data.series || []).map((s) => ({ ...s, label: s.day.slice(5).split('-').reverse().join('/') }));
  const active = data.spot_status === 'ACTIVE';

  return (
    <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4" data-testid="dt-views-chart">
      <div className="flex items-center justify-between flex-wrap gap-2 mb-3">
        <p className="text-xs font-bold text-white/80 flex items-center gap-1.5">
          <Eye className="w-4 h-4 text-[#D9B35A]" /> Visites de votre vitrine — 30 derniers jours
        </p>
        <div className="flex items-center gap-3 text-[10px] text-white/50">
          <span data-testid="dt-views-total"><b className="text-white/90 text-sm">{data.total_30d ?? 0}</b> visites</span>
          {active && (
            <span className="inline-flex items-center gap-1" data-testid="dt-views-spot">
              <Video className="w-3 h-3 text-[#D9B35A]" /> <b className="text-white/90">{data.spot_views ?? 0}</b> lectures du spot
            </span>
          )}
        </div>
      </div>
      <div className="h-32">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={series} margin={{ top: 4, right: 4, left: -26, bottom: 0 }}>
            <defs>
              <linearGradient id="viewsGold" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#D9B35A" stopOpacity={0.5} />
                <stop offset="100%" stopColor="#D9B35A" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <XAxis dataKey="label" tick={{ fontSize: 9, fill: 'rgba(255,255,255,0.35)' }}
              tickLine={false} axisLine={false} interval={6} />
            <YAxis allowDecimals={false} tick={{ fontSize: 9, fill: 'rgba(255,255,255,0.35)' }}
              tickLine={false} axisLine={false} width={30} />
            <Tooltip
              contentStyle={{ background: '#1a1028', border: '1px solid rgba(217,179,90,0.3)', borderRadius: 10, fontSize: 11 }}
              labelStyle={{ color: '#D9B35A' }}
              formatter={(v) => [`${v} visite${v > 1 ? 's' : ''}`, 'Vitrine']} />
            <Area type="monotone" dataKey="views" stroke="#D9B35A" strokeWidth={1.8}
              fill="url(#viewsGold)" isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <p className="text-[9px] text-white/35 mt-2">Diffusez un spot pour attirer plus de visiteurs — comparez les lectures du spot aux visites de la vitrine.</p>
    </div>
  );
};
