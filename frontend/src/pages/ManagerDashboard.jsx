import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Briefcase, IndianRupee, CircleCheckBig, TrendingUp, LineChart, PieChart, Users, MapPin, ListChecks, Lightbulb, Activity,
  BrainCircuit, UploadCloud, Shuffle, FileText, Send, UserCog, RefreshCw, CheckCircle2, AlertCircle, Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, KpiTile, RiskBadge, StatusBadge, LoadingBlock, ErrorState, EmptyState, ViewAll, PageHeader, SampleBadge } from "@/components/common";
import { TrendChart, Donut, RISK_COLORS } from "@/components/charts";
import FieldMap from "@/components/FieldMap";
import CasesTable from "@/components/case/CasesTable";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { useMe } from "@/context/AppContext";
import { inr, inrShort, fmtTime, fmtDateTime } from "@/lib/format";

const RANGES = [["7d", "7D"], ["30d", "30D"], ["90d", "90D"], ["1y", "1Y"]];

function QuickActions() {
  const api = useApi();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const remind = async () => {
    setBusy(true);
    try {
      const r = (await api.post("/reminders/due")).data;
      toast.success(`Reminders for ${r.promises} promise(s) due in 2 days`, { description: `Sent ${r.sent} · demo addresses logged ${r.skipped_demo} · already reminded ${r.already} · failed ${r.failed}` });
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const items = [
    ["Upload Overdue Data", UploadCloud, () => nav("/upload"), "from-violet-600 to-indigo-600"],
    ["Allocate Agents", Shuffle, () => nav("/allocation"), "from-blue-600 to-sky-600"],
    ["View Reports", FileText, () => nav("/reports"), "from-slate-700 to-slate-600"],
    ["Track Recovery", TrendingUp, () => nav("/analytics"), "from-emerald-600 to-teal-600"],
    ["Send Reminders", Send, remind, "from-amber-500 to-orange-600"],
    ["Manage Agents", UserCog, () => nav("/agents"), "from-fuchsia-600 to-violet-600"],
  ];
  return (
    <GlassCard title="Quick Actions" icon={Zap} testId="quick-actions">
      <div className="grid grid-cols-2 gap-2.5">
        {items.map(([t, Icon, fn, g]) => (
          <button key={t} onClick={fn} disabled={busy && t === "Send Reminders"} data-testid={`qa-${t.toLowerCase().replace(/ /g, "-")}`}
            className={`flex items-center gap-2 rounded-xl bg-gradient-to-r ${g} px-3 py-3 text-left text-xs font-semibold text-white transition-transform hover:-translate-y-0.5 disabled:opacity-60`}>
            <Icon className="h-4 w-4 shrink-0" />{t}
          </button>
        ))}
      </div>
    </GlassCard>
  );
}

function AiInsights({ ai }) {
  const s = ai.sentiment;
  const tot = s.positive + s.neutral + s.negative || 1;
  return (
    <GlassCard title="AI Insights" icon={BrainCircuit} testId="ai-insights" action={<span className="text-[11px] text-slate-500">{ai.assessed} assessed · {ai.fallback} fallback</span>}>
      <p className="label-xs mb-2">High-risk alerts</p>
      <ul className="mb-4 space-y-2">
        {ai.high_risk.length === 0 && <li className="text-xs text-slate-500">No high-risk active cases.</li>}
        {ai.high_risk.map((c) => (
          <li key={c.id}><Link to={`/cases/${c.id}`} className="block rounded-lg border border-red-500/20 bg-red-500/5 p-2.5 hover:bg-red-500/10" data-testid={`ai-alert-${c.case_number}`}>
            <div className="flex items-center justify-between text-xs"><span className="font-semibold text-white">{c.case_number} · {c.customer_name}</span><RiskBadge risk="high" score={c.risk_score} /></div>
            <p className="mt-1 text-[11px] text-slate-400">{c.next_best_action}</p>
          </Link></li>
        ))}
      </ul>
      <p className="label-xs mb-2">Recovery opportunities</p>
      <ul className="mb-4 space-y-1.5">
        {ai.opportunities.length === 0 && <li className="text-xs text-slate-500">Opportunities appear once interactions are analysed.</li>}
        {ai.opportunities.map((c) => (
          <li key={c.id} className="text-xs text-slate-300"><Link to={`/cases/${c.id}`} className="hover:text-white"><span className="text-emerald-300">●</span> {c.customer_name} – {c.ai_opportunity || "positive sentiment, outstanding " + inr(c.outstanding)}</Link></li>
        ))}
      </ul>
      <p className="label-xs mb-2">Borrower sentiment</p>
      <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-800">
        <div className="bg-emerald-500" style={{ width: `${(s.positive / tot) * 100}%` }} /><div className="bg-slate-500" style={{ width: `${(s.neutral / tot) * 100}%` }} /><div className="bg-red-500" style={{ width: `${(s.negative / tot) * 100}%` }} />
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-slate-400"><span>Positive {s.positive}</span><span>Neutral {s.neutral}</span><span>Negative {s.negative}</span></div>
      <p className="mt-3 text-[10px] text-slate-500">AI suggestions support human decisions; they never act on a customer automatically.</p>
    </GlassCard>
  );
}

function RecentCases({ cases }) {
  return (
    <GlassCard title="Recent Cases" icon={ListChecks} action={<ViewAll to="/cases" testId="recent-cases-view-all" />} testId="recent-cases" className="overflow-hidden">
      <div className="-mx-5 overflow-x-auto">
        <table className="w-full min-w-[520px] text-sm">
          <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500"><th className="px-5 py-2">ID</th><th>Customer</th><th className="text-right">Amount</th><th className="text-right">DPD</th><th className="pl-4">Risk</th><th className="pr-5">Status</th></tr></thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.id} className="border-t border-white/5 hover:bg-white/[.03]">
                <td className="px-5 py-2.5"><Link to={`/cases/${c.id}`} className="font-semibold text-violet-300 hover:text-violet-200">{c.case_number}</Link></td>
                <td className="text-slate-200">{c.customer_name} <SampleBadge show={c.is_demo} /></td>
                <td className="tnum text-right">{inr(c.outstanding)}</td><td className="tnum text-right">{c.dpd}</td>
                <td className="pl-4"><RiskBadge risk={c.risk_category} /></td><td className="pr-5"><StatusBadge status={c.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </GlassCard>
  );
}

export default function ManagerDashboard() {
  const api = useApi();
  const { me } = useMe();
  const [range, setRange] = useState("30d");
  const q = useQuery({ queryKey: ["dash-manager", range], queryFn: async () => (await api.get("/dashboard/manager", { params: { range } })).data, refetchInterval: useRealtimeInterval(30000) });
  if (q.isLoading) return <LoadingBlock rows={8} h="h-24" />;
  if (q.error) return <ErrorState message={apiError(q.error)} onRetry={q.refetch} />;
  const d = q.data;
  const k = d.kpis;
  const spark = d.trend.map((t) => t.recovered);
  return (
    <div className="space-y-5">
      <PageHeader title="Manager Dashboard" subtitle={`Monitor · Plan · Recover — welcome back, ${me?.name?.split(" ")[0]}`}
        actions={<>
          <div className="flex rounded-full border border-slate-700 bg-[#0b1024] p-1" role="group" aria-label="Date range">
            {RANGES.map(([v, l]) => <button key={v} onClick={() => setRange(v)} data-testid={`range-${v}`} className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${range === v ? "nav-active text-white" : "text-slate-400 hover:text-white"}`}>{l}</button>)}
          </div>
          <Button variant="outline" size="sm" onClick={() => q.refetch()} data-testid="dashboard-refresh-btn"><RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${q.isFetching ? "animate-spin" : ""}`} />Refresh</Button>
        </>} />
      {k.total_cases === 0 && <EmptyState title="No cases yet" hint="Upload a CSV of overdue accounts to get started." action={<Button asChild size="sm"><Link to="/upload">Upload cases</Link></Button>} />}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiTile testId="kpi-active-cases" color="violet" icon={Briefcase} value={k.active_cases} caption="Total Active Cases" spark={spark} />
        <KpiTile testId="kpi-outstanding" color="green" icon={IndianRupee} value={inrShort(k.outstanding)} caption="Outstanding Dues" spark={d.trend.map((t) => t.outstanding)} />
        <KpiTile testId="kpi-recovered" color="blue" icon={CircleCheckBig} value={inrShort(k.recovered)} caption={`Total Recovered · ${inrShort(k.recovered_in_period)} this period`} delta={k.recovered_change_pct} spark={spark} />
        <KpiTile testId="kpi-collection-rate" color="amber" icon={TrendingUp} value={`${k.collection_rate}%`} caption="Collection Rate" spark={spark} />
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <GlassCard title="Recovery Trend" icon={LineChart} className="xl:col-span-6" testId="recovery-trend"><TrendChart data={d.trend} /></GlassCard>
        <GlassCard title="Risk Distribution" icon={PieChart} className="xl:col-span-3" testId="risk-distribution">
          <Donut data={d.risk} colors={RISK_COLORS} centerLabel="Active cases" height={170} />
        </GlassCard>
        <GlassCard title="Agent Performance" icon={Users} className="xl:col-span-3" action={<ViewAll to="/agents" testId="agents-view-all" />} testId="agent-performance">
          <ul className="space-y-4">
            {d.agents.map((a, i) => (
              <li key={a.id} data-testid={`agent-perf-${i}`}>
                <div className="mb-1.5 flex items-center justify-between text-sm"><span className="font-medium text-slate-100">{a.name}{!a.available && <span className="ml-1 text-[10px] text-slate-500">(off)</span>}</span><span className="tnum font-semibold text-white">{a.collection_rate}%</span></div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800"><div className="h-full rounded-full bg-gradient-to-r from-violet-500 to-sky-400" style={{ width: `${Math.min(a.collection_rate, 100)}%` }} /></div>
                <div className="mt-1 text-[11px] text-slate-500">{a.active_cases} active · {inrShort(a.recovered)} recovered</div>
              </li>
            ))}
          </ul>
        </GlassCard>
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <GlassCard title="Top Overdue Locations" icon={MapPin} className="xl:col-span-4" testId="top-locations">
          <FieldMap height={250} points={d.locations.map((l) => ({ lat: l.lat, lng: l.lng, kind: "loc", risk: l.count > 3 ? "high" : l.count > 1 ? "medium" : "low", radius: 6 + Math.min(l.count, 8), title: l.city, subtitle: `${l.count} active cases`, amount: l.outstanding }))} />
          <ul className="mt-3 space-y-1 text-xs">{d.locations.slice(0, 3).map((l) => <li key={l.pin_code} className="flex justify-between text-slate-300"><span>{l.city} ({l.pin_code})</span><span className="tnum">{l.count} · {inrShort(l.outstanding)}</span></li>)}</ul>
        </GlassCard>
        <div className="xl:col-span-5"><RecentCases cases={d.recent_cases} /></div>
        <div className="space-y-4 xl:col-span-3">
          <GlassCard title="Key Insights" icon={Lightbulb} testId="key-insights">
            <ul className="space-y-2">{d.insights.map((i) => <li key={i.text} className="flex gap-2 text-xs text-slate-300">{i.tone === "good" ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" /> : <AlertCircle className="h-4 w-4 shrink-0 text-amber-400" />}{i.text}</li>)}</ul>
          </GlassCard>
          <GlassCard title="Recent Activity" icon={Activity} action={<ViewAll to="/audit" testId="activity-view-all" />} testId="recent-activity">
            <ul className="space-y-2.5">
              {d.recent_activity.length === 0 && <li className="text-xs text-slate-500">No activity yet.</li>}
              {d.recent_activity.slice(0, 6).map((a) => (
                <li key={a.id} className="flex items-start justify-between gap-2 text-xs"><Link to={`/cases/${a.case_id}`} className="text-slate-300 hover:text-white">{a.title} <span className="text-slate-500">({a.case_number})</span></Link><span className="shrink-0 text-slate-500" title={fmtDateTime(a.created_at)}>{fmtTime(a.created_at)}</span></li>
              ))}
            </ul>
          </GlassCard>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2"><AiInsights ai={d.ai} /><QuickActions /></div>
      <GlassCard title="Overdue Cases" icon={ListChecks} action={<ViewAll to="/cases" testId="overdue-view-all" />} testId="overdue-cases"><CasesTable pageSize={8} /></GlassCard>
    </div>
  );
}
