import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Briefcase, IndianRupee, CircleCheckBig, Star, FolderKanban, MapPinned, Zap, PhoneCall, CalendarPlus, StickyNote, Link2,
  Handshake, BarChart3, Activity, CalendarDays, AlertCircle, CheckCircle2, MapPin, Navigation,
} from "lucide-react";
import { GlassCard, KpiTile, RiskBadge, LoadingBlock, ErrorState, EmptyState, ViewAll, StatusBadge } from "@/components/common";
import { Ring } from "@/components/charts";
import FieldMap from "@/components/FieldMap";
import CaseActionDialog from "@/components/case/CaseActionDialog";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { useMe, useGps } from "@/context/AppContext";
import { inr, inrShort, fmtTime, fmtDateTime } from "@/lib/format";

const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good Morning" : h < 17 ? "Good Afternoon" : "Good Evening"; };
const RISK_ICON = { high: "bg-red-500/20 text-red-300", medium: "bg-amber-500/20 text-amber-300", low: "bg-emerald-500/20 text-emerald-300" };

function MyCases({ cases }) {
  const [f, setF] = useState("all");
  const counts = { high: 0, medium: 0, low: 0 };
  cases.forEach((c) => { if (counts[c.risk_category] !== undefined) counts[c.risk_category] += 1; });
  const shown = cases.filter((c) => f === "all" || c.risk_category === f).slice(0, 6);
  const tabs = [["all", `All (${cases.length})`], ["high", `High Risk (${counts.high})`], ["medium", `Medium (${counts.medium})`], ["low", `Low (${counts.low})`]];
  return (
    <GlassCard title="My Cases" icon={FolderKanban} action={<ViewAll to="/cases" testId="my-cases-view-all" />} testId="my-cases" className="xl:col-span-5">
      <div className="mb-3 flex flex-wrap gap-2">
        {tabs.map(([v, l]) => <button key={v} onClick={() => setF(v)} data-testid={`my-cases-filter-${v}`} className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${f === v ? "nav-active border-transparent text-white" : "border-slate-700 text-slate-400 hover:text-white"}`}>{l}</button>)}
      </div>
      {shown.length === 0 ? <EmptyState title="No cases in this filter" hint="New assignments appear here automatically." /> : (
        <ul className="divide-y divide-white/5">
          {shown.map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-2.5" data-testid={`my-case-${c.case_number}`}>
              <div className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${RISK_ICON[c.risk_category] || RISK_ICON.low}`}>{c.risk_category === "low" ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}</div>
              <div className="min-w-0 flex-1"><div className="text-sm font-semibold text-white">{c.case_number}</div><div className="truncate text-xs text-slate-400">{c.customer_name} · {c.customer_code}</div></div>
              <div className="text-right"><div className="tnum text-sm font-semibold">{inr(c.outstanding)}</div><div className="tnum text-[11px] text-slate-400">{c.dpd} DPD</div></div>
              <div className="hidden sm:block"><RiskBadge risk={c.risk_category} /></div>
              <Link to={`/cases/${c.id}`} data-testid={`my-case-view-${c.case_number}`} className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-violet-500">View →</Link>
            </li>
          ))}
        </ul>
      )}
    </GlassCard>
  );
}

function QuickActions({ cases }) {
  const [mode, setMode] = useState(null);
  const items = [
    ["call", "Call Customer", PhoneCall, "from-emerald-500 to-green-600"], ["visit", "Schedule Visit", CalendarPlus, "from-blue-500 to-sky-600"],
    ["note", "Add Notes", StickyNote, "from-violet-500 to-indigo-600"], ["payment", "Share Payment Link", Link2, "from-teal-500 to-cyan-600"],
    ["ptp", "Record Promise-to-Pay", Handshake, "from-amber-500 to-orange-600"],
  ];
  return (
    <GlassCard title="Quick Actions" icon={Zap} testId="agent-quick-actions" className="xl:col-span-3">
      <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-1">
        {items.map(([m, t, Icon, g]) => (
          <button key={m} onClick={() => setMode(m)} data-testid={`agent-qa-${m}`} className={`flex items-center gap-3 rounded-xl bg-gradient-to-r ${g} px-4 py-3.5 text-left text-sm font-semibold text-white shadow-lg transition-transform hover:-translate-y-0.5`}>
            <Icon className="h-5 w-5 shrink-0" />{t}
          </button>
        ))}
      </div>
      <p className="mt-3 text-[11px] text-slate-500">Calls open your phone dialer from the case page; outcomes are logged here.</p>
      {mode && <CaseActionDialog open={!!mode} onOpenChange={(o) => !o && setMode(null)} mode={mode} cases={cases} />}
    </GlassCard>
  );
}

export default function AgentDashboard() {
  const api = useApi();
  const { me } = useMe();
  const gps = useGps();
  const q = useQuery({ queryKey: ["dash-agent"], queryFn: async () => (await api.get("/dashboard/agent")).data, refetchInterval: useRealtimeInterval(20000), refetchOnWindowFocus: true });
  if (q.isLoading) return <LoadingBlock rows={8} h="h-24" />;
  if (q.error) return <ErrorState message={apiError(q.error)} onRetry={q.refetch} />;
  const d = q.data;
  const k = d.kpis;
  const points = [
    ...d.cases.map((c) => ({ lat: c.lat, lng: c.lng, kind: "case", risk: c.risk_category, title: `${c.case_number} · ${c.customer_name}`, subtitle: `${c.city} · ${c.dpd} DPD`, amount: c.outstanding, link: `/cases/${c.id}` })),
    ...d.checkins.map((v) => ({ lat: v.lat, lng: v.lng, kind: "visit", title: `Visit: ${v.customer_name}`, subtitle: fmtDateTime(v.at) })),
    ...(gps.active && gps.pos ? [{ ...gps.pos, kind: "me", title: "You are here" }] : []),
  ];
  const ACT_ICON = { payment: CircleCheckBig, call: PhoneCall, visit: MapPin, promise: Handshake };
  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white sm:text-3xl" data-testid="page-title">{greet()}, {me?.name?.split(" ")[0]}!</h1>
          <p className="text-sm text-slate-400">Keep going. You're making a difference.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 font-semibold text-emerald-300"><span className="pulse-dot h-2 w-2 rounded-full bg-emerald-400" />Online</span>
          <button onClick={() => (gps.active ? gps.stop() : gps.start())} data-testid="dashboard-gps-btn" className={`flex items-center gap-1.5 rounded-full border px-3 py-1.5 font-semibold ${gps.active ? "border-sky-500/40 bg-sky-500/10 text-sky-300" : "border-slate-600 text-slate-300"}`}>
            <Navigation className="h-3.5 w-3.5" />{gps.active ? `On duty · live ±${Math.round(gps.pos?.accuracy || 0)}m · go off duty` : "Off duty · go on duty"}
          </button>
          {d.agent?.city && <span className="flex items-center gap-1 text-slate-400"><MapPin className="h-3.5 w-3.5" />{d.agent.city}</span>}
        </div>
      </div>
      {gps.active && <p className="text-[11px] text-slate-400" data-testid="duty-sharing-note">While you're on duty, your managers see your live location so nearby cases can be assigned to you.{gps.lastSent ? ` Last shared ${gps.lastSent.toLocaleTimeString()}.` : ""} Going off duty stops sharing and clears it.</p>}
      {gps.error && <ErrorState message={gps.error.startsWith("Could not") ? gps.error : `${gps.error}. You can still work; GPS check-in will be unavailable until permission is granted.`} />}
      {!d.agent && <ErrorState message="Your account is not linked to an agent profile yet. Ask a manager to set you up as an agent." />}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <KpiTile testId="kpi-my-cases" color="violet" icon={Briefcase} value={k.assigned} caption="My Assigned Cases" />
        <KpiTile testId="kpi-my-outstanding" color="green" icon={IndianRupee} value={inrShort(k.outstanding)} caption="Total Outstanding" />
        <KpiTile testId="kpi-recovered-today" color="blue" icon={CircleCheckBig} value={inrShort(k.recovered_today)} caption={`Recovered Today · ${k.recovered_today_count} payment(s)`} />
        <KpiTile testId="kpi-performance" color="amber" icon={Star} value={`${k.performance}%`} caption="My Performance (collection rate)" />
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <MyCases cases={d.cases} />
        <GlassCard title="Field Activity Map" icon={MapPinned} className="xl:col-span-4" testId="field-activity-map">
          <FieldMap points={points} height={330} />
          <p className="mt-2 text-[11px] text-slate-500">Markers: customer PIN locations (risk-coloured), your past check-ins (violet){gps.active ? ", your live position (blue)" : ""}. Tap a marker to navigate.</p>
        </GlassCard>
        <QuickActions cases={d.cases} />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <GlassCard title="Recovery Progress" icon={BarChart3} testId="recovery-progress">
          <div className="flex items-center gap-5">
            <div className="text-center"><Ring pct={d.progress.collection_rate} /><div className="text-xs text-slate-400">Collection Rate</div></div>
            <ul className="flex-1 space-y-3 text-sm">
              <li className="flex justify-between"><span className="flex items-center gap-2 text-slate-300"><span className="h-2 w-2 rounded-full bg-emerald-400" />Recovered</span><span className="tnum font-semibold">{inrShort(d.progress.recovered)}</span></li>
              <li className="flex justify-between"><span className="flex items-center gap-2 text-slate-300"><span className="h-2 w-2 rounded-full bg-blue-400" />Pending</span><span className="tnum font-semibold">{inrShort(d.progress.pending)}</span></li>
              <li className="flex justify-between"><span className="flex items-center gap-2 text-slate-300"><span className="h-2 w-2 rounded-full bg-amber-400" />At Risk</span><span className="tnum font-semibold">{inrShort(d.progress.at_risk)}</span></li>
            </ul>
          </div>
        </GlassCard>
        <GlassCard title="Today's Activity" icon={Activity} action={<ViewAll to="/history/calls" testId="today-view-all" />} testId="today-activity">
          {d.today.length === 0 ? <EmptyState title="No activity yet today" hint="Calls, visits, promises and payments you log today show here." /> : (
            <ul className="space-y-3">
              {d.today.slice(0, 6).map((a) => { const I = ACT_ICON[a.type] || Activity; return (
                <li key={a.id} className="flex gap-3 text-sm"><div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-violet-500/15"><I className="h-4 w-4 text-violet-300" /></div>
                  <Link to={`/cases/${a.case_id}`} className="min-w-0 flex-1 text-slate-200 hover:text-white">{a.title} <span className="text-slate-500">({a.case_number})</span></Link><span className="text-xs text-slate-500">{fmtTime(a.created_at)}</span></li>); })}
            </ul>
          )}
        </GlassCard>
        <GlassCard title="Upcoming Visits" icon={CalendarDays} action={<ViewAll to="/history/visits" testId="visits-view-all" />} testId="upcoming-visits">
          {d.visits.length === 0 ? <EmptyState title="No visits scheduled" hint="Schedule a field visit from Quick Actions." /> : (
            <ul className="space-y-3">
              {d.visits.slice(0, 5).map((v) => (
                <li key={v.id} className="flex items-center gap-3 text-sm" data-testid={`upcoming-visit-${v.id}`}>
                  <MapPin className="h-5 w-5 shrink-0 text-blue-400" />
                  <Link to={`/cases/${v.case_id}`} className="min-w-0 flex-1"><div className="truncate font-semibold text-white">{v.customer_name}</div><div className="truncate text-xs text-slate-400">{v.address}</div></Link>
                  <div className="text-right"><div className="tnum text-xs text-slate-300">{fmtDateTime(v.scheduled_at)}</div><StatusBadge status={v.status} /></div>
                </li>
              ))}
            </ul>
          )}
          {d.promises.length > 0 && (
            <div className="mt-4 border-t border-white/5 pt-3">
              <p className="label-xs mb-2">Upcoming promises</p>
              {d.promises.slice(0, 3).map((p) => <Link key={p.id} to={`/cases/${p.case_id}`} className="flex justify-between py-1 text-xs text-slate-300 hover:text-white"><span>{p.customer_name}</span><span className="tnum">{inr(p.amount)} · {p.promised_date}</span></Link>)}
            </div>
          )}
        </GlassCard>
      </div>
    </div>
  );
}
