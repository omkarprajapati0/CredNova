import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Shuffle, Sparkles, History, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { GlassCard, PageHeader, RiskBadge, LoadingBlock, ErrorState, EmptyState, Field, Spinner } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { inr, fmtDateTime } from "@/lib/format";

function AssignDialog({ target, agents, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const [agentId, setAgentId] = useState(target.agentId || "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const reassign = !!target.case.assigned_agent_id;
  const go = async () => {
    if (!agentId) return toast.error("Choose an agent");
    if (reassign && reason.trim().length < 3) return toast.error("Give a reason for the reassignment");
    setBusy(true);
    try {
      await api.post("/allocation/assign", { case_id: target.case.id, agent_id: agentId, reason, source: target.agentId && target.agentId === agentId ? "recommended" : "manual" });
      toast.success("Case allocated – agent notified");
      qc.invalidateQueries();
      onClose();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="border-slate-700 bg-[#0d1329]" data-testid="assign-dialog">
        <DialogHeader><DialogTitle>{reassign ? "Reassign case" : "Assign case"} {target.case.case_number}</DialogTitle>
          <DialogDescription>{target.case.customer_name} · {inr(target.case.outstanding)} · {target.case.dpd} DPD{reassign && ` · currently ${target.case.assigned_agent_name}`}</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Agent">
            <Select value={agentId} onValueChange={setAgentId}>
              <SelectTrigger className="h-10 border-slate-700 bg-[#0b1024]" data-testid="assign-agent-select"><SelectValue placeholder="Select agent" /></SelectTrigger>
              <SelectContent>{agents.filter((a) => a.id !== target.case.assigned_agent_id).map((a) => <SelectItem key={a.id} value={a.id} disabled={!a.available}>{a.name} · {a.active_cases || 0}/{a.capacity}{!a.available ? " (unavailable)" : ""}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <Field label={reassign ? "Reason for reassignment (required)" : "Note (optional)"}><Input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="assign-reason-input" /></Field>
        </div>
        <DialogFooter><Button variant="ghost" onClick={onClose}>Cancel</Button><Button onClick={go} disabled={busy} className="bg-violet-600 hover:bg-violet-500" data-testid="assign-confirm-btn">{busy && <Spinner className="mr-2" />}Confirm</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function Allocation() {
  const api = useApi();
  const [params] = useSearchParams();
  const caseParam = params.get("case") || "";
  const [target, setTarget] = useState(null);
  const recs = useQuery({ queryKey: ["recs", caseParam], queryFn: async () => (await api.get("/allocation/recommendations", { params: { case_ids: caseParam, limit: 25 } })).data });
  const agents = useQuery({ queryKey: ["agents"], queryFn: async () => (await api.get("/agents")).data });
  const hist = useQuery({ queryKey: ["assign-history"], queryFn: async () => (await api.get("/allocation/history")).data });
  return (
    <div className="space-y-5">
      <PageHeader title="Case Allocation" subtitle="Recommendations weigh PIN coverage, workload vs capacity, availability, risk and DPD. You always make the final call." />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <GlassCard title={caseParam ? "Recommendation for selected case" : "Unassigned cases by priority"} icon={Sparkles} className="xl:col-span-2" testId="allocation-recommendations">
          {recs.isLoading ? <LoadingBlock rows={5} h="h-16" /> : recs.error ? <ErrorState message={apiError(recs.error)} /> : recs.data.length === 0 ? (
            <EmptyState title="All active cases are allocated" hint="New imports will appear here for allocation." />
          ) : (
            <ul className="space-y-3">
              {recs.data.map(({ case: c, options }) => (
                <li key={c.id} className="rounded-xl border border-white/5 bg-white/[.02] p-3" data-testid={`rec-${c.case_number}`}>
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Link to={`/cases/${c.id}`} className="font-semibold text-violet-300">{c.case_number}</Link><span className="text-slate-200">{c.customer_name}</span>
                    <RiskBadge risk={c.risk_category} score={c.risk_score} /><span className="tnum text-xs text-slate-400">{inr(c.outstanding)} · {c.dpd} DPD · PIN {c.pin_code} · priority {c.priority}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {options.length === 0 && <span className="text-xs text-amber-300">No available agent with capacity</span>}
                    {options.map((o, i) => (
                      <button key={o.agent_id} onClick={() => setTarget({ case: c, agentId: o.agent_id })} data-testid={`rec-assign-${c.case_number}-${i}`}
                        className={`rounded-lg border px-3 py-1.5 text-left text-xs transition-colors ${i === 0 ? "border-violet-500/50 bg-violet-500/15 hover:bg-violet-500/25" : "border-slate-700 hover:border-slate-500"}`}>
                        <div className="font-semibold text-white">{i === 0 && "★ "}{o.agent_name} <span className="tnum text-slate-400">· {o.score}</span></div>
                        <div className="text-[10px] text-slate-400">{o.reasons.join(" · ")}</div>
                      </button>
                    ))}
                    <Button size="sm" variant="ghost" onClick={() => setTarget({ case: c })} data-testid={`rec-override-${c.case_number}`}><Shuffle className="mr-1 h-3.5 w-3.5" />Choose another</Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </GlassCard>
        <GlassCard title="Agent workload" icon={Users} testId="agent-workload">
          <ul className="space-y-3">
            {(agents.data || []).map((a) => (
              <li key={a.id}>
                <div className="flex justify-between text-sm"><span className="text-slate-200">{a.name}{!a.available && <span className="ml-1 text-[10px] text-red-300">unavailable</span>}</span><span className="tnum text-xs text-slate-400">{a.active_cases || 0}/{a.capacity}</span></div>
                <div className="mt-1 h-1.5 rounded-full bg-slate-800"><div className={`h-full rounded-full ${(a.active_cases || 0) >= a.capacity ? "bg-red-500" : "bg-gradient-to-r from-emerald-500 to-sky-500"}`} style={{ width: `${Math.min(((a.active_cases || 0) / a.capacity) * 100, 100)}%` }} /></div>
                <div className="mt-0.5 text-[10px] text-slate-500">PINs: {a.pin_codes.join(", ") || "none set"}</div>
              </li>
            ))}
          </ul>
        </GlassCard>
      </div>
      <GlassCard title="Assignment history" icon={History} testId="assignment-history">
        {(hist.data || []).length === 0 ? <EmptyState title="No assignments yet" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-sm">
            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500"><th className="py-2">Case</th><th>From</th><th>To</th><th>By</th><th>Source</th><th>Reason</th><th>Date</th></tr></thead>
            <tbody>{hist.data.slice(0, 50).map((h) => (
              <tr key={h.id} className="border-t border-white/5"><td className="py-2"><Link className="text-violet-300" to={`/cases/${h.case_id}`}>{h.case_number}</Link></td><td className="text-slate-400">{h.previous_agent_name || "—"}</td><td className="text-slate-200">{h.new_agent_name}</td><td className="text-slate-400">{h.assigned_by_name}</td><td className="capitalize text-slate-400">{h.source}</td><td className="text-slate-400">{h.reason || "—"}</td><td className="text-xs text-slate-500">{fmtDateTime(h.created_at)}</td></tr>
            ))}</tbody></table></div>
        )}
      </GlassCard>
      {target && <AssignDialog target={target} agents={agents.data || []} onClose={() => setTarget(null)} />}
    </div>
  );
}
