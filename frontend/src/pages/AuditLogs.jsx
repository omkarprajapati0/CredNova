import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search, ShieldCheck } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { GlassCard, PageHeader, LoadingBlock, ErrorState, EmptyState, Pager } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { fmtDateTime, label } from "@/lib/format";

const GROUPS = ["auth", "csv", "case", "ai", "call", "visit", "ptp", "payment", "note", "reminder", "user", "settings", "report", "agent"];

export default function AuditLogs() {
  const api = useApi();
  const [p, setP] = useState({ q: "", action: "", page: 1 });
  const q = useQuery({ queryKey: ["audit", p], queryFn: async () => (await api.get("/audit-logs", { params: p })).data, placeholderData: (x) => x });
  return (
    <div>
      <PageHeader title="Audit Logs" subtitle="Immutable trail of logins, imports, assignments, AI analyses, field activity and payment verification" />
      <GlassCard icon={ShieldCheck} title="Events" testId="audit-table">
        <div className="mb-4 flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
            <Input value={p.q} onChange={(e) => setP({ ...p, q: e.target.value, page: 1 })} placeholder="Search actor, action or record id" className="h-10 border-slate-700 bg-[#0b1024] pl-9" data-testid="audit-search-input" /></div>
          <Select value={p.action || "all"} onValueChange={(v) => setP({ ...p, action: v === "all" ? "" : v, page: 1 })}>
            <SelectTrigger className="h-10 w-full border-slate-700 bg-[#0b1024] sm:w-48" data-testid="audit-action-filter"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All event types</SelectItem>{GROUPS.map((g) => <SelectItem key={g} value={g}>{label(g)}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        {q.isLoading ? <LoadingBlock rows={8} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.items.length === 0 ? <EmptyState title="No events" /> : (
          <>
            <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-sm">
              <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500"><th className="py-2">Time</th><th>Actor</th><th>Event</th><th>Record</th><th>Details</th></tr></thead>
              <tbody>{q.data.items.map((a) => (
                <tr key={a.id} className="border-t border-white/5 align-top" data-testid={`audit-row-${a.id}`}>
                  <td className="whitespace-nowrap py-2.5 text-xs text-slate-400">{fmtDateTime(a.created_at)}</td>
                  <td><div className="text-slate-200">{a.actor_name}</div><div className="text-[10px] text-slate-500">{label(a.actor_role)}</div></td>
                  <td><span className="rounded bg-violet-500/10 px-1.5 py-0.5 font-mono text-[11px] text-violet-300">{a.action}</span></td>
                  <td className="text-xs text-slate-400">{label(a.entity_type)}<div className="font-mono text-[10px] text-slate-600">{a.entity_id?.slice(0, 13)}</div></td>
                  <td className="max-w-[360px] break-words font-mono text-[11px] text-slate-400">{Object.keys(a.details || {}).length ? JSON.stringify(a.details) : "—"}</td>
                </tr>))}</tbody></table></div>
            <Pager page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(page) => setP({ ...p, page })} />
          </>
        )}
      </GlassCard>
    </div>
  );
}
