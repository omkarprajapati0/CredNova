import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Shuffle, Sparkles, History, Users, Navigation, MapPinned, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { GlassCard, PageHeader, RiskBadge, LoadingBlock, ErrorState, EmptyState, Field, Spinner } from "@/components/common";
import FieldMap from "@/components/FieldMap";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { inr, fmtDateTime } from "@/lib/format";

const dist = (o) => (o.distance_km == null ? "distance unknown" : `${o.distance_km} km${o.travel_minutes != null ? ` · ${o.travel_minutes} min road` : " · straight-line"}`);

export function BasisTag({ basis }) {
  if (!basis) return <span className="rounded-full bg-slate-700/40 px-1.5 py-0.5 text-[10px] text-slate-400">no location</span>;
  return basis === "live"
    ? <span className="rounded-full bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">live</span>
    : <span className="rounded-full bg-slate-600/30 px-1.5 py-0.5 text-[10px] text-slate-300">area</span>;
}

function agoMin(iso) {
  if (!iso) return "";
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  return m < 1 ? "just now" : `${m} min ago`;
}

function agentPoints(agents) {
  return agents.filter((a) => a.position).map((a) => ({
    lat: a.position.lat, lng: a.position.lng, kind: a.position.basis === "live" ? "agent" : "agent-area",
    title: a.name, subtitle: a.position.basis === "live" ? `Live · ${agoMin(a.last_seen_at)}` : "Off duty · coverage area",
  }));
}

function AssignDialog({ target, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const [agentId, setAgentId] = useState(target.agentId || "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const reassign = !!target.case.assigned_agent_id;
  const opts = useQuery({ queryKey: ["case-options", target.case.id], queryFn: async () => (await api.get(`/allocation/case-options/${target.case.id}`)).data.options });
  const nearestId = (opts.data || []).find((o) => !o.blocked)?.agent_id;
  const go = async () => {
    if (!agentId) return toast.error("Choose an agent");
    if (reassign && reason.trim().length < 3) return toast.error("Give a reason for the reassignment");
    setBusy(true);
    try {
      const source = target.agentId && target.agentId === agentId ? "recommended" : agentId === nearestId ? "nearest" : "manual";
      await api.post("/allocation/assign", { case_id: target.case.id, agent_id: agentId, reason, source });
      toast.success("Case allocated – agent notified");
      qc.invalidateQueries();
      onClose();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg border-slate-700 bg-[#0d1329]" data-testid="assign-dialog">
        <DialogHeader><DialogTitle>{reassign ? "Reassign case" : "Assign case"} {target.case.case_number}</DialogTitle>
          <DialogDescription>{target.case.customer_name} · {inr(target.case.outstanding)} · {target.case.dpd} DPD · PIN {target.case.pin_code}{target.case.city ? ` (${target.case.city})` : ""}{reassign && ` · currently ${target.case.assigned_agent_name}`}</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Agents, nearest first" hint="Road distance/time uses Mapbox where available; otherwise distance is straight-line. Live = on-duty GPS · Area = coverage area">
            {opts.isLoading ? <LoadingBlock rows={3} h="h-10" /> : opts.error ? <ErrorState message={apiError(opts.error)} /> : (
              <div className="max-h-64 space-y-1.5 overflow-y-auto pr-1" data-testid="assign-agent-list">
                {opts.data.map((o, i) => (
                  <button key={o.agent_id} type="button" disabled={!!o.blocked} onClick={() => setAgentId(o.agent_id)} data-testid={`assign-agent-option-${o.agent_id}`}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${agentId === o.agent_id ? "border-violet-500 bg-violet-500/15" : "border-slate-700 hover:border-slate-500"}`}>
                    <span>
                      <span className="font-semibold text-white">{i === 0 && !o.blocked && "★ "}{o.agent_name}</span>
                      <span className="ml-2 text-slate-400">{o.workload}/{o.capacity} cases{o.covers_pin ? " · covers PIN" : ""}{o.blocked ? ` · ${o.blocked}` : ""}</span>
                    </span>
                    <span className="flex items-center gap-1.5 tnum text-slate-200">{dist(o)} <BasisTag basis={o.basis} /></span>
                  </button>
                ))}
              </div>
            )}
          </Field>
          <Field label={reassign ? "Reason for reassignment (required)" : "Note (optional)"}><Input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="assign-reason-input" /></Field>
        </div>
        <DialogFooter><Button variant="ghost" onClick={onClose} data-testid="assign-cancel-btn">Cancel</Button><Button onClick={go} disabled={busy} className="bg-violet-600 hover:bg-violet-500" data-testid="assign-confirm-btn">{busy && <Spinner className="mr-2" />}Confirm</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AutoAllocateDialog({ caseIds, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const plan = useQuery({ queryKey: ["auto-plan", caseIds], gcTime: 0, queryFn: async () => (await api.post("/allocation/auto/preview", { case_ids: caseIds, limit: 200 })).data });
  const [picked, setPicked] = useState({}); // case_id -> agent_id | null (excluded)
  const [busy, setBusy] = useState(false);
  const rows = useMemo(() => plan.data?.items || [], [plan.data]);
  const choice = (r) => (r.case_id in picked ? picked[r.case_id] : r.agent_id);
  const selected = rows.filter((r) => choice(r));
  const points = useMemo(() => [
    ...rows.map((r) => ({ lat: r.lat, lng: r.lng, kind: "case", risk: r.risk_category, title: `${r.case_number} · ${r.customer_name}`, subtitle: `→ ${r.agent_name} · ${dist(r)}`, amount: r.outstanding })),
    ...agentPoints(plan.data?.agents || []),
  ], [rows, plan.data]);
  const apply = async () => {
    if (!selected.length) return toast.error("Select at least one case");
    setBusy(true);
    try {
      const res = (await api.post("/allocation/auto/apply", { items: selected.map((r) => ({ case_id: r.case_id, agent_id: choice(r) })) })).data;
      toast.success(`${res.assigned.length} case(s) allocated – agents notified${res.skipped.length ? ` · ${res.skipped.length} skipped` : ""}`);
      res.skipped.forEach((s) => toast.warning(`${s.case_number || "Case"}: ${s.reason}`));
      qc.invalidateQueries();
      onClose();
    } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[92vh] max-w-5xl overflow-y-auto border-slate-700 bg-[#0d1329]" data-testid="auto-allocate-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Wand2 className="h-5 w-5 text-violet-300" />Auto-allocate by location</DialogTitle>
          <DialogDescription>Each unassigned case goes to the nearest available agent with free capacity, highest priority first. On-duty agents use their live location; others use the closest PIN they cover. Review, change or untick rows, then confirm.</DialogDescription>
        </DialogHeader>
        {plan.isLoading ? <LoadingBlock rows={5} h="h-12" /> : plan.error ? <ErrorState message={apiError(plan.error)} onRetry={plan.refetch} /> : (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2 text-xs" data-testid="auto-plan-summary">
              <span className="rounded-full bg-violet-500/15 px-3 py-1 text-violet-200">{rows.length} case(s) planned</span>
              <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-emerald-200">{plan.data.agents_live} agent(s) live on duty</span>
              <span className="rounded-full bg-slate-600/30 px-3 py-1 text-slate-300">{plan.data.agents_available} available agent(s)</span>
              {plan.data.unplaced.length > 0 && <span className="rounded-full bg-amber-500/15 px-3 py-1 text-amber-200">{plan.data.unplaced.length} could not be placed</span>}
            </div>
            {rows.length === 0 ? <EmptyState title="Nothing to allocate" hint={plan.data.unplaced.length ? "No available agent has free capacity." : "All active cases already have an agent."} /> : (
              <>
                <FieldMap points={points} height={260} />
                <p className="text-[11px] text-slate-500">Green = live agent · dashed grey = off-duty agent's coverage area · coloured = cases by risk.</p>
                <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-sm" data-testid="auto-plan-table">
                  <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500">
                    <th className="w-8 py-2"><Checkbox checked={selected.length === rows.length} onCheckedChange={(v) => setPicked(v ? {} : Object.fromEntries(rows.map((r) => [r.case_id, null])))} data-testid="auto-select-all" /></th>
                    <th>Case</th><th>Location</th><th>Agent</th><th>Distance</th></tr></thead>
                  <tbody>{rows.map((r) => {
                    const agentId = choice(r);
                    const opts = [{ agent_id: r.agent_id, agent_name: r.agent_name, distance_km: r.distance_km, basis: r.basis }, ...r.alternatives];
                    const cur = opts.find((o) => o.agent_id === agentId) || opts[0];
                    return (
                      <tr key={r.case_id} className="border-t border-white/5" data-testid={`auto-row-${r.case_number}`}>
                        <td className="py-2"><Checkbox checked={!!agentId} onCheckedChange={(v) => setPicked({ ...picked, [r.case_id]: v ? r.agent_id : null })} data-testid={`auto-check-${r.case_number}`} /></td>
                        <td><div className="font-semibold text-violet-300">{r.case_number}</div><div className="text-xs text-slate-400">{r.customer_name} · {inr(r.outstanding)} <RiskBadge risk={r.risk_category} /></div></td>
                        <td className="text-xs text-slate-400">PIN {r.pin_code}<div>{r.city || "Unmapped"}</div></td>
                        <td>
                          <Select value={agentId || r.agent_id} onValueChange={(v) => setPicked({ ...picked, [r.case_id]: v })} disabled={!agentId}>
                            <SelectTrigger className="h-8 w-60 border-slate-700 bg-[#0b1024] text-xs" data-testid={`auto-agent-${r.case_number}`}><SelectValue /></SelectTrigger>
                            <SelectContent>{opts.map((o, i) => <SelectItem key={o.agent_id} value={o.agent_id}>{i === 0 ? "★ " : ""}{o.agent_name} · {dist(o)}</SelectItem>)}</SelectContent>
                          </Select>
                        </td>
                        <td className="tnum text-xs text-slate-200"><span className="flex items-center gap-1.5">{dist(cur)} <BasisTag basis={cur.basis} /></span></td>
                      </tr>
                    );
                  })}</tbody>
                </table></div>
              </>
            )}
            {plan.data.unplaced.length > 0 && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-200" data-testid="auto-unplaced">
                Not placed: {plan.data.unplaced.map((u) => u.case_number).join(", ")} — {plan.data.unplaced[0].reason}.
              </div>
            )}
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} data-testid="auto-cancel-btn">Cancel</Button>
          <Button onClick={apply} disabled={busy || plan.isLoading || !selected.length} className="bg-violet-600 hover:bg-violet-500" data-testid="auto-confirm-btn">
            {busy && <Spinner className="mr-2" />}Allocate {selected.length} case(s)
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function Allocation() {
  const api = useApi();
  const [params] = useSearchParams();
  const caseParam = params.get("case") || "";
  const [target, setTarget] = useState(null);
  const [auto, setAuto] = useState(false);
  const recs = useQuery({ queryKey: ["recs", caseParam], queryFn: async () => (await api.get("/allocation/recommendations", { params: { case_ids: caseParam, limit: 25 } })).data });
  const agents = useQuery({ queryKey: ["agents"], queryFn: async () => (await api.get("/agents")).data, refetchInterval: useRealtimeInterval(30000) });
  const hist = useQuery({ queryKey: ["assign-history"], queryFn: async () => (await api.get("/allocation/history")).data });
  const mapPoints = useMemo(() => [
    ...(recs.data || []).map(({ case: c }) => ({ lat: c.lat, lng: c.lng, kind: "case", risk: c.risk_category, title: `${c.case_number} · ${c.customer_name}`, subtitle: `PIN ${c.pin_code} · unassigned`, amount: c.outstanding, link: `/cases/${c.id}` })),
    ...agentPoints(agents.data || []),
  ], [recs.data, agents.data]);
  const liveCount = (agents.data || []).filter((a) => a.position?.basis === "live").length;
  return (
    <div className="space-y-5">
      <PageHeader title="Case Allocation" subtitle="Nearest agent first: on-duty agents by live location, others by the closest PIN they cover. Workload and availability are respected. You always make the final call."
        actions={<Button onClick={() => setAuto(true)} className="bg-violet-600 hover:bg-violet-500" data-testid="auto-allocate-btn"><Wand2 className="mr-2 h-4 w-4" />Auto-allocate nearby</Button>} />
      <GlassCard title={`Agents & unassigned cases · ${liveCount} live`} icon={MapPinned} testId="allocation-map">
        <FieldMap points={mapPoints} height={300} />
        <p className="mt-2 text-[11px] text-slate-500">Green = on-duty agent's live location · dashed grey = off-duty agent's coverage area · coloured = unassigned cases by risk. Agents share location only while on duty.</p>
      </GlassCard>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <GlassCard title={caseParam ? "Nearest agents for selected case" : "Unassigned cases by priority"} icon={Sparkles} className="xl:col-span-2" testId="allocation-recommendations">
          {recs.isLoading ? <LoadingBlock rows={5} h="h-16" /> : recs.error ? <ErrorState message={apiError(recs.error)} /> : recs.data.length === 0 ? (
            <EmptyState title="All active cases are allocated" hint="New imports will appear here for allocation." />
          ) : (
            <ul className="space-y-3">
              {recs.data.map(({ case: c, options }) => (
                <li key={c.id} className="rounded-xl border border-white/5 bg-white/[.02] p-3" data-testid={`rec-${c.case_number}`}>
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Link to={`/cases/${c.id}`} className="font-semibold text-violet-300">{c.case_number}</Link><span className="text-slate-200">{c.customer_name}</span>
                    <RiskBadge risk={c.risk_category} score={c.risk_score} /><span className="tnum text-xs text-slate-400">{inr(c.outstanding)} · {c.dpd} DPD · PIN {c.pin_code}{c.city ? ` · ${c.city}` : ""} · priority {c.priority}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {options.length === 0 && <span className="text-xs text-amber-300">No available agent with capacity</span>}
                    {options.map((o, i) => (
                      <button key={o.agent_id} onClick={() => setTarget({ case: c, agentId: o.agent_id })} data-testid={`rec-assign-${c.case_number}-${i}`}
                        className={`rounded-lg border px-3 py-1.5 text-left text-xs transition-colors ${i === 0 ? "border-violet-500/50 bg-violet-500/15 hover:bg-violet-500/25" : "border-slate-700 hover:border-slate-500"}`}>
                        <div className="flex items-center gap-1.5 font-semibold text-white">{i === 0 && "★ "}{o.agent_name} <span className="tnum text-slate-300">· {dist(o)}</span> <BasisTag basis={o.basis} /></div>
                        <div className="text-[10px] text-slate-400">{o.reasons.slice(1).join(" · ")}</div>
                      </button>
                    ))}
                    <Button size="sm" variant="ghost" onClick={() => setTarget({ case: c })} data-testid={`rec-override-${c.case_number}`}><Shuffle className="mr-1 h-3.5 w-3.5" />Choose another</Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </GlassCard>
        <GlassCard title="Agent workload & duty" icon={Users} testId="agent-workload">
          <ul className="space-y-3">
            {(agents.data || []).map((a) => (
              <li key={a.id} data-testid={`workload-${a.id}`}>
                <div className="flex justify-between text-sm"><span className="text-slate-200">{a.name}{!a.available && <span className="ml-1 text-[10px] text-red-300">unavailable</span>}</span><span className="tnum text-xs text-slate-400">{a.active_cases || 0}/{a.capacity}</span></div>
                <div className="mt-1 h-1.5 rounded-full bg-slate-800"><div className={`h-full rounded-full ${(a.active_cases || 0) >= a.capacity ? "bg-red-500" : "bg-gradient-to-r from-emerald-500 to-sky-500"}`} style={{ width: `${Math.min(((a.active_cases || 0) / a.capacity) * 100, 100)}%` }} /></div>
                <div className="mt-0.5 flex items-center gap-1 text-[10px]" data-testid={`duty-${a.id}`}>
                  {a.position?.basis === "live"
                    ? <span className="flex items-center gap-1 text-emerald-300"><Navigation className="h-3 w-3" />On duty · live {agoMin(a.last_seen_at)}</span>
                    : <span className="text-slate-500">{a.on_duty ? "On duty · waiting for location" : "Off duty"} · PINs: {a.pin_codes.join(", ") || "none set"}</span>}
                </div>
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
              <tr key={h.id} className="border-t border-white/5"><td className="py-2"><Link className="text-violet-300" to={`/cases/${h.case_id}`}>{h.case_number}</Link></td><td className="text-slate-400">{h.previous_agent_name || "—"}</td><td className="text-slate-200">{h.new_agent_name}</td><td className="text-slate-400">{h.assigned_by_name}</td><td className="capitalize text-slate-400">{(h.source || "").replace("_", " ")}</td><td className="text-slate-400">{h.reason || "—"}</td><td className="text-xs text-slate-500">{fmtDateTime(h.created_at)}</td></tr>
            ))}</tbody></table></div>
        )}
      </GlassCard>
      {target && <AssignDialog target={target} onClose={() => setTarget(null)} />}
      {auto && <AutoAllocateDialog caseIds={caseParam ? [caseParam] : []} onClose={() => setAuto(false)} />}
    </div>
  );
}
