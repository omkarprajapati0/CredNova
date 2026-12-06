import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { inrShort, inr, label } from "@/lib/format";

const tip = { contentStyle: { background: "#131b38", border: "1px solid #26304f", borderRadius: 10, color: "#f1f5f9", fontSize: 12 }, labelStyle: { color: "#94a3b8" } };
export const RISK_COLORS = { high: "#ef4444", medium: "#f59e0b", low: "#10b981" };
export const PALETTE = ["#8b5cf6", "#10b981", "#3b82f6", "#f59e0b", "#ef4444", "#38bdf8"];

export const TrendChart = ({ data, height = 260 }) => (
  <div style={{ height }} data-testid="trend-chart">
    <ResponsiveContainer>
      <AreaChart data={data} margin={{ left: -10, right: 8, top: 8 }}>
        <defs>
          <linearGradient id="gRec" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#10b981" stopOpacity={0.45} /><stop offset="100%" stopColor="#10b981" stopOpacity={0} /></linearGradient>
          <linearGradient id="gOut" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8b5cf6" stopOpacity={0.35} /><stop offset="100%" stopColor="#8b5cf6" stopOpacity={0} /></linearGradient>
        </defs>
        <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="label" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={18} />
        <YAxis yAxisId="o" tickFormatter={inrShort} tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} width={64} />
        <YAxis yAxisId="r" orientation="right" tickFormatter={inrShort} tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} width={54} />
        <Tooltip {...tip} formatter={(v, n) => [inr(v), n]} />
        <Legend wrapperStyle={{ fontSize: 12, color: "#cbd5e1" }} iconType="circle" />
        <Area yAxisId="o" type="monotone" name="Outstanding" dataKey="outstanding" stroke="#a78bfa" fill="url(#gOut)" strokeWidth={2.5} dot={false} />
        <Area yAxisId="r" type="monotone" name="Recovered" dataKey="recovered" stroke="#10b981" fill="url(#gRec)" strokeWidth={2.5} dot={false} />
      </AreaChart>
    </ResponsiveContainer>
  </div>
);

export const Donut = ({ data, centerLabel, centerValue, colors, height = 200 }) => {
  const total = data.reduce((s, d) => s + d.value, 0);
  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row" data-testid="donut-chart">
      <div className="relative" style={{ width: height, height }}>
        <ResponsiveContainer>
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={2} stroke="none">
              {data.map((d, i) => <Cell key={d.name} fill={colors?.[d.name] || PALETTE[i % PALETTE.length]} />)}
            </Pie>
            <Tooltip {...tip} formatter={(v, n) => [v, label(n)]} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div><div className="tnum text-2xl font-bold text-white">{centerValue ?? total}</div><div className="text-[11px] text-slate-400">{centerLabel}</div></div>
        </div>
      </div>
      <ul className="space-y-2 text-sm">
        {data.map((d, i) => (
          <li key={d.name} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: colors?.[d.name] || PALETTE[i % PALETTE.length] }} />
            <span className="w-20 capitalize text-slate-300">{label(d.name)}</span>
            <span className="tnum font-semibold text-white">{total ? Math.round((d.value / total) * 100) : 0}%</span>
            <span className="tnum text-xs text-slate-500">({d.value})</span>
          </li>
        ))}
      </ul>
    </div>
  );
};

export const Bars = ({ data, x, bars, height = 240, money }) => (
  <div style={{ height }} data-testid="bar-chart">
    <ResponsiveContainer>
      <BarChart data={data} margin={{ left: -10, right: 8, top: 8 }}>
        <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey={x} tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={label} />
        <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={money ? inrShort : undefined} width={60} />
        <Tooltip {...tip} cursor={{ fill: "rgba(139,92,246,.08)" }} formatter={(v, n) => [money ? inr(v) : v, n]} labelFormatter={label} />
        {bars.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} iconType="circle" />}
        {bars.map((b, i) => <Bar key={b.key} dataKey={b.key} name={b.name} fill={b.color || PALETTE[i]} radius={[6, 6, 0, 0]} maxBarSize={44} />)}
      </BarChart>
    </ResponsiveContainer>
  </div>
);

export const Ring = ({ pct, size = 150 }) => {
  const r = 58, c = 2 * Math.PI * r, v = Math.min(Math.max(pct || 0, 0), 100);
  return (
    <svg width={size} height={size} viewBox="0 0 140 140" data-testid="progress-ring">
      <circle cx="70" cy="70" r={r} stroke="#1e293b" strokeWidth="12" fill="none" />
      <circle cx="70" cy="70" r={r} stroke="url(#ringG)" strokeWidth="12" fill="none" strokeLinecap="round" strokeDasharray={c}
        strokeDashoffset={c - (v / 100) * c} transform="rotate(-90 70 70)" style={{ transition: "stroke-dashoffset 800ms ease" }} />
      <defs><linearGradient id="ringG"><stop offset="0%" stopColor="#10b981" /><stop offset="100%" stopColor="#38bdf8" /></linearGradient></defs>
      <text x="70" y="76" textAnchor="middle" className="tnum" fill="#fff" fontSize="26" fontWeight="700">{Math.round(v)}%</text>
    </svg>
  );
};
