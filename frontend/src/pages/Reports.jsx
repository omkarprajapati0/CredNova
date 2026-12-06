import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Download, Printer, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, PageHeader, LoadingBlock, ErrorState, EmptyState, RiskBadge, StatusBadge } from "@/components/common";
import ReportFilters from "@/components/ReportFilters";
import { useApi, apiError } from "@/lib/api";
import { inr, inrShort, label } from "@/lib/format";

export default function Reports() {
  const api = useApi();
  const [f, setF] = useState({ range: "30d", agent_id: "", risk: "", status: "active" });
  const an = useQuery({ queryKey: ["analytics", f], queryFn: async () => (await api.get("/analytics", { params: f })).data, placeholderData: (p) => p });
  const cases = useQuery({ queryKey: ["report-cases", f], queryFn: async () => (await api.get("/cases", { params: { ...f, page_size: 200, sort: "priority" } })).data, placeholderData: (p) => p });
  const exportCsv = async () => {
    try {
      const res = await api.get("/reports/cases.csv", { params: f, responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url; a.download = `recoveriq-cases-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
      URL.revokeObjectURL(url);
      toast.success("CSV exported");
    } catch (e) { toast.error(apiError(e)); }
  };
  const d = an.data;
  return (
    <div className="space-y-5">
      <PageHeader title="Reports" subtitle={`Recovery report · generated ${new Date().toLocaleString("en-GB")}`}
        actions={<><Button variant="outline" onClick={exportCsv} data-testid="export-csv-btn"><Download className="mr-1.5 h-4 w-4" />Export CSV</Button><Button onClick={() => window.print()} className="bg-violet-600 hover:bg-violet-500" data-testid="print-report-btn"><Printer className="mr-1.5 h-4 w-4" />Print</Button></>} />
      <ReportFilters f={f} setF={setF} />
      <div className="print-area space-y-5">
        {an.isLoading ? <LoadingBlock rows={3} /> : an.error ? <ErrorState message={apiError(an.error)} /> : (
          <GlassCard title="Portfolio summary" icon={FileText} testId="report-summary">
            <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
              {[["Active cases", d.kpis.active_cases], ["Outstanding", inr(d.kpis.outstanding)], ["Recovered (all time)", inr(d.kpis.recovered)], ["Collection rate", `${d.kpis.collection_rate}%`],
                ["Recovered in period", inr(d.period_recovered)], ["Payment success", d.payment_success_rate === null ? "—" : `${d.payment_success_rate}%`],
                ["PTP success", d.ptp_success_rate === null ? "—" : `${d.ptp_success_rate}%`], ["High-risk active", d.risk.find((r) => r.name === "high")?.value ?? 0]].map(([k, v]) => (
                <div key={k}><div className="label-xs">{k}</div><div className="tnum mt-1 text-lg font-bold text-white">{v}</div></div>
              ))}
            </div>
            <div className="mt-5 grid gap-4 md:grid-cols-2">
              <div><p className="label-xs mb-2">DPD ageing</p><table className="w-full text-xs">{d.ageing.map((a) => <tr key={a.bucket} className="border-t border-white/5"><td className="py-1.5">{a.bucket} days</td><td className="tnum text-right">{a.cases}</td><td className="tnum text-right">{inrShort(a.outstanding)}</td></tr>)}</table></div>
              <div><p className="label-xs mb-2">Agent performance</p><table className="w-full text-xs">{d.agents.map((a) => <tr key={a.name} className="border-t border-white/5"><td className="py-1.5">{a.name}</td><td className="tnum text-right">{a.active_cases} active</td><td className="tnum text-right">{inrShort(a.recovered)}</td><td className="tnum text-right">{a.collection_rate}%</td></tr>)}</table></div>
            </div>
          </GlassCard>
        )}
        <GlassCard title={`Cases (${cases.data?.total ?? 0}${cases.data?.total > 200 ? ", first 200 shown – export CSV for all" : ""})`} testId="report-cases">
          {cases.isLoading ? <LoadingBlock /> : !cases.data?.items.length ? <EmptyState title="No cases for these filters" /> : (
            <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-xs">
              <thead><tr className="text-left text-slate-500"><th className="py-2">Case</th><th>Customer</th><th>Loan</th><th className="text-right">Outstanding</th><th className="text-right">DPD</th><th>Risk</th><th>Status</th><th>Agent</th></tr></thead>
              <tbody>{cases.data.items.map((c) => <tr key={c.id} className="border-t border-white/5"><td className="py-1.5 font-semibold">{c.case_number}</td><td>{c.customer_name}</td><td className="font-mono">{c.loan_number}</td><td className="tnum text-right">{inr(c.outstanding)}</td><td className="tnum text-right">{c.dpd}</td><td><RiskBadge risk={c.risk_category} score={c.risk_score} /></td><td><StatusBadge status={c.status} /></td><td>{c.assigned_agent_name || "—"}</td></tr>)}</tbody>
            </table></div>
          )}
        </GlassCard>
        <p className="text-[10px] text-slate-500">Filters: {label(f.range)} · agent {f.agent_id || "all"} · risk {f.risk || "all"} · status {f.status || "all"}. Records marked as sample data are demo records.</p>
      </div>
    </div>
  );
}
