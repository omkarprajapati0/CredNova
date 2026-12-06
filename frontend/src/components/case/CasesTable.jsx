import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpDown, Search, MoreHorizontal, Flag } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { RiskBadge, StatusBadge, LoadingBlock, ErrorState, EmptyState, Pager, SampleBadge } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { inr, label } from "@/lib/format";
import { useMe } from "@/context/AppContext";

const STATUSES = ["active", "new", "assigned", "contacted", "follow_up", "promise_to_pay", "partially_paid", "escalated", "recovered", "closed"];
const COLS = [["case_number", "Case"], ["customer_name", "Customer"], [null, "Loan No."], ["outstanding", "Outstanding"], ["dpd", "DPD"], ["risk_score", "Risk"], [null, "Status"], [null, "Agent"]];

export default function CasesTable({ pageSize = 10, rowActions, initialStatus = "active", agents = [] }) {
  const api = useApi();
  const { isManager } = useMe();
  const [p, setP] = useState({ q: "", risk: "", status: initialStatus, agent_id: "", sort: "priority", order: "desc", page: 1 });
  const set = (x) => setP((o) => ({ ...o, page: 1, ...x }));
  const query = useQuery({
    queryKey: ["cases", p, pageSize],
    queryFn: async () => (await api.get("/cases", { params: { ...p, page_size: pageSize, risk: p.risk === "all" ? "" : p.risk, agent_id: p.agent_id === "all" ? "" : p.agent_id } })).data,
    placeholderData: (prev) => prev,
    refetchInterval: useRealtimeInterval(30000),
  });
  const sortBy = (k) => k && set({ sort: k, order: p.sort === k && p.order === "desc" ? "asc" : "desc", page: p.page });
  const d = query.data;
  return (
    <div data-testid="cases-table">
      <div className="mb-4 flex flex-col gap-2 md:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <Input value={p.q} onChange={(e) => set({ q: e.target.value })} placeholder="Search name, loan, case, PIN…" className="h-10 border-slate-700 bg-[#0b1024] pl-9" data-testid="cases-search-input" />
        </div>
        <Select value={p.risk || "all"} onValueChange={(v) => set({ risk: v })}>
          <SelectTrigger className="h-10 w-full border-slate-700 bg-[#0b1024] md:w-36" data-testid="cases-risk-filter"><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="all">All risk</SelectItem><SelectItem value="high">High</SelectItem><SelectItem value="medium">Medium</SelectItem><SelectItem value="low">Low</SelectItem></SelectContent>
        </Select>
        <Select value={p.status || "all"} onValueChange={(v) => set({ status: v === "all" ? "" : v })}>
          <SelectTrigger className="h-10 w-full border-slate-700 bg-[#0b1024] md:w-44" data-testid="cases-status-filter"><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="all">All statuses</SelectItem>{STATUSES.map((s) => <SelectItem key={s} value={s}>{s === "active" ? "Active (open)" : label(s)}</SelectItem>)}</SelectContent>
        </Select>
        {isManager && agents.length > 0 && (
          <Select value={p.agent_id || "all"} onValueChange={(v) => set({ agent_id: v })}>
            <SelectTrigger className="h-10 w-full border-slate-700 bg-[#0b1024] md:w-44" data-testid="cases-agent-filter"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All agents</SelectItem>{agents.map((a) => <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>)}</SelectContent>
          </Select>
        )}
      </div>
      {query.isLoading ? <LoadingBlock rows={6} /> : query.error ? <ErrorState message={apiError(query.error)} onRetry={query.refetch} /> : d.items.length === 0 ? (
        <EmptyState title="No cases match" hint="Try clearing filters or upload new overdue accounts." />
      ) : (
        <>
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-white/5 text-left text-[11px] uppercase tracking-wider text-slate-500">
                {COLS.map(([k, l]) => (
                  <th key={l} className={`px-3 py-2.5 ${["Outstanding", "DPD"].includes(l) ? "text-right" : ""}`}>
                    {k ? <button onClick={() => sortBy(k)} className="inline-flex items-center gap-1 hover:text-slate-200" data-testid={`sort-${k}`}>{l}<ArrowUpDown className={`h-3 w-3 ${p.sort === k ? "text-violet-400" : ""}`} /></button> : l}
                  </th>))}
                <th className="px-3 py-2.5 text-right">Action</th>
              </tr></thead>
              <tbody>
                {d.items.map((c) => (
                  <tr key={c.id} className="border-b border-white/5 transition-colors hover:bg-white/[.03]" data-testid={`case-row-${c.case_number}`}>
                    <td className="px-3 py-3"><Link to={`/cases/${c.id}`} className="font-semibold text-violet-300 hover:text-violet-200">{c.case_number}</Link>{c.flagged && <Flag className="ml-1 inline h-3 w-3 text-red-400" aria-label="Flagged" />}</td>
                    <td className="px-3"><div className="text-slate-100">{c.customer_name} <SampleBadge show={c.is_demo} /></div><div className="text-[11px] text-slate-500">{c.customer_code} · {c.city || c.pin_code}</div></td>
                    <td className="px-3 font-mono text-xs text-slate-300">{c.loan_number}</td>
                    <td className="tnum px-3 text-right">{inr(c.outstanding)}</td>
                    <td className="tnum px-3 text-right">{c.dpd}</td>
                    <td className="px-3"><RiskBadge risk={c.risk_category} score={c.risk_score} /></td>
                    <td className="px-3"><StatusBadge status={c.status} /></td>
                    <td className="px-3 text-slate-300">{c.assigned_agent_name || <span className="text-amber-300/80">Unassigned</span>}</td>
                    <td className="px-3 text-right">
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild><button className="rounded-lg p-1.5 hover:bg-white/10" aria-label="Row actions" data-testid={`case-actions-${c.case_number}`}><MoreHorizontal className="h-4 w-4" /></button></DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="border-slate-700 bg-[#0d1329]">
                          <DropdownMenuItem asChild><Link to={`/cases/${c.id}`}>View details</Link></DropdownMenuItem>
                          {rowActions?.(c, query.refetch)}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="space-y-2 md:hidden">
            {d.items.map((c) => (
              <li key={c.id}><Link to={`/cases/${c.id}`} className="block rounded-xl border border-white/5 bg-white/[.02] p-3" data-testid={`case-card-${c.case_number}`}>
                <div className="flex items-center justify-between"><span className="font-semibold text-white">{c.case_number}</span><RiskBadge risk={c.risk_category} score={c.risk_score} /></div>
                <div className="mt-1 text-sm text-slate-300">{c.customer_name} · <span className="tnum">{inr(c.outstanding)}</span> · {c.dpd} DPD</div>
                <div className="mt-1.5 flex items-center justify-between"><StatusBadge status={c.status} /><span className="text-xs text-slate-500">{c.assigned_agent_name || "Unassigned"}</span></div>
              </Link></li>
            ))}
          </ul>
          <Pager page={d.page} pageSize={d.page_size} total={d.total} onPage={(page) => setP((o) => ({ ...o, page }))} />
        </>
      )}
    </div>
  );
}
