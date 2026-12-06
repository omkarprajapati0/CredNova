import { useQuery } from "@tanstack/react-query";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useApi } from "@/lib/api";
import { label } from "@/lib/format";

const STATUSES = ["active", "new", "assigned", "contacted", "follow_up", "promise_to_pay", "partially_paid", "escalated", "recovered", "closed"];
const tr = "h-9 w-full border-slate-700 bg-[#0b1024] sm:w-40";

export default function ReportFilters({ f, setF, showRange = true }) {
  const api = useApi();
  const agents = useQuery({ queryKey: ["agents"], queryFn: async () => (await api.get("/agents")).data });
  const s = (k) => (v) => setF({ ...f, [k]: v === "all" ? "" : v });
  return (
    <div className="no-print flex flex-col gap-2 sm:flex-row sm:flex-wrap" data-testid="report-filters">
      {showRange && (
        <Select value={f.range} onValueChange={s("range")}>
          <SelectTrigger className={tr} data-testid="filter-range"><SelectValue /></SelectTrigger>
          <SelectContent>{[["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"], ["1y", "Last 1 year"]].map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent>
        </Select>
      )}
      <Select value={f.agent_id || "all"} onValueChange={s("agent_id")}>
        <SelectTrigger className={tr} data-testid="filter-agent"><SelectValue /></SelectTrigger>
        <SelectContent><SelectItem value="all">All agents</SelectItem>{(agents.data || []).map((a) => <SelectItem key={a.id} value={a.id}>{a.name}</SelectItem>)}</SelectContent>
      </Select>
      <Select value={f.risk || "all"} onValueChange={s("risk")}>
        <SelectTrigger className={tr} data-testid="filter-risk"><SelectValue /></SelectTrigger>
        <SelectContent><SelectItem value="all">All risk levels</SelectItem>{["high", "medium", "low"].map((r) => <SelectItem key={r} value={r}>{label(r)}</SelectItem>)}</SelectContent>
      </Select>
      <Select value={f.status || "all"} onValueChange={s("status")}>
        <SelectTrigger className={tr} data-testid="filter-status"><SelectValue /></SelectTrigger>
        <SelectContent><SelectItem value="all">All statuses</SelectItem>{STATUSES.map((x) => <SelectItem key={x} value={x}>{label(x)}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  );
}
