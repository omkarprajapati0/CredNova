import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { LineChart, PieChart, BarChart3, Users, Smartphone, Handshake, Smile, Layers } from "lucide-react";
import { GlassCard, PageHeader, KpiTile, LoadingBlock, ErrorState, EmptyState } from "@/components/common";
import { TrendChart, Donut, Bars, RISK_COLORS } from "@/components/charts";
import ReportFilters from "@/components/ReportFilters";
import { useApi, apiError } from "@/lib/api";
import { inrShort } from "@/lib/format";
import { Briefcase, IndianRupee, CircleCheckBig, TrendingUp } from "lucide-react";

const SENT = { positive: "#10b981", neutral: "#64748b", negative: "#ef4444" };

export default function Analytics() {
  const api = useApi();
  const [f, setF] = useState({ range: "90d", agent_id: "", risk: "", status: "" });
  const q = useQuery({ queryKey: ["analytics", f], queryFn: async () => (await api.get("/analytics", { params: f })).data, placeholderData: (p) => p });
  const d = q.data;
  return (
    <div className="space-y-5">
      <PageHeader title="Analytics" subtitle="Every figure is computed live from case, payment and promise records" actions={<ReportFilters f={f} setF={setF} />} />
      {q.isLoading ? <LoadingBlock rows={6} h="h-28" /> : q.error ? <ErrorState message={apiError(q.error)} onRetry={q.refetch} /> : d.kpis.total_cases === 0 ? (
        <EmptyState title="No data for these filters" hint="Change the filters or import cases." />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
            <KpiTile testId="an-kpi-active" color="violet" icon={Briefcase} value={d.kpis.active_cases} caption={`Active cases (of ${d.kpis.total_cases})`} />
            <KpiTile testId="an-kpi-outstanding" color="green" icon={IndianRupee} value={inrShort(d.kpis.outstanding)} caption="Total outstanding" />
            <KpiTile testId="an-kpi-recovered" color="blue" icon={CircleCheckBig} value={inrShort(d.kpis.recovered)} caption={`Recovered · ${inrShort(d.period_recovered)} in period`} />
            <KpiTile testId="an-kpi-rate" color="amber" icon={TrendingUp} value={`${d.kpis.collection_rate}%`} caption="Collection rate" />
          </div>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <GlassCard title="Recovery vs outstanding" icon={LineChart} className="xl:col-span-2" testId="an-trend"><TrendChart data={d.trend} height={280} /></GlassCard>
            <GlassCard title="Risk distribution (active)" icon={PieChart} testId="an-risk"><Donut data={d.risk} colors={RISK_COLORS} centerLabel="cases" /></GlassCard>
          </div>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <GlassCard title="DPD ageing (active)" icon={Layers} testId="an-ageing"><Bars data={d.ageing} x="bucket" money bars={[{ key: "outstanding", name: "Outstanding", color: "#8b5cf6" }]} /></GlassCard>
            <GlassCard title="Agent performance (recovered in period)" icon={Users} testId="an-agents"><Bars data={d.agents} x="name" money bars={[{ key: "recovered", name: "Recovered", color: "#10b981" }, { key: "outstanding", name: "Outstanding", color: "#3b82f6" }]} /></GlassCard>
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
            <GlassCard title="Digital vs field" icon={Smartphone} testId="an-channels"><Donut data={d.channels.map((c) => ({ name: c.name, value: c.amount }))} centerValue={inrShort(d.channels.reduce((s, c) => s + c.amount, 0))} centerLabel="recovered" height={150} format={inrShort} /></GlassCard>
            <GlassCard title="Payment success rate" icon={CircleCheckBig} testId="an-payment-rate">
              <div className="tnum text-4xl font-bold text-white">{d.payment_success_rate === null ? "—" : `${d.payment_success_rate}%`}</div>
              <p className="mt-2 text-xs text-slate-400">{d.payments_summary.successful} successful · {d.payments_summary.failed} failed · {d.payments_summary.pending} pending · {d.payments_summary.refunded} refunded</p>
            </GlassCard>
            <GlassCard title="Promise-to-Pay success" icon={Handshake} testId="an-ptp-rate">
              <div className="tnum text-4xl font-bold text-white">{d.ptp_success_rate === null ? "—" : `${d.ptp_success_rate}%`}</div>
              <p className="mt-2 text-xs text-slate-400">{d.ptp_summary.fulfilled} fulfilled · {d.ptp_summary.broken} broken · {d.ptp_summary.total} created</p>
            </GlassCard>
            <GlassCard title="Borrower sentiment" icon={Smile} testId="an-sentiment"><Donut data={d.sentiment} colors={SENT} centerLabel="cases" height={150} /></GlassCard>
          </div>
          <GlassCard title="Case status mix" icon={BarChart3} testId="an-statuses"><Bars data={d.statuses} x="name" bars={[{ key: "value", name: "Cases", color: "#38bdf8" }]} height={220} /></GlassCard>
        </>
      )}
    </div>
  );
}
