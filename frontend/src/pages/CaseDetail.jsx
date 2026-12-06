import { useState } from "react";
import { useParams, Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Phone, Mail, MapPin, BrainCircuit, PhoneCall, StickyNote, CalendarPlus, Handshake, Link2, RefreshCw, Flag, Send, ListOrdered,
  History, Navigation, LogIn, LogOut, Receipt, FlaskConical, Shuffle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { GlassCard, RiskBadge, StatusBadge, LoadingBlock, ErrorState, EmptyState, ConfirmDialog, SampleBadge, Spinner } from "@/components/common";
import CaseActionDialog from "@/components/case/CaseActionDialog";
import ReceiptDialog from "@/components/case/ReceiptDialog";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { useMe, useGps } from "@/context/AppContext";
import { inr, fmtDate, fmtDateTime, label } from "@/lib/format";

const FACTOR_LABEL = {
  dpd: "Days past due", amount: "Outstanding amount", missed_emis: "Missed EMIs", payment_history: "Payment track record", broken_promises: "Broken promises",
  interactions: "Interaction outcomes & sentiment", recent_misses: "Recent missed EMIs", promise_reliability: "Promise reliability",
  contactability: "Reachability", willingness: "Willingness to engage", repayment_progress: "Repayment progress", exposure: "Amount at stake",
};
const CONF_STYLE = { high: "text-emerald-300 border-emerald-500/40", medium: "text-amber-300 border-amber-500/40", low: "text-red-300 border-red-500/40" };

function RiskPanel({ a, c, onRerun, rerunning }) {
  if (!a) return <GlassCard title="AI Risk Assessment" icon={BrainCircuit}><EmptyState title="Not assessed yet" action={<Button size="sm" onClick={onRerun}>Run analysis</Button>} /></GlassCard>;
  const statusTag = { ai: ["LLM + deterministic", "text-emerald-300 border-emerald-500/40"], fallback: ["Deterministic fallback", "text-amber-300 border-amber-500/40"], no_data: ["Deterministic (no notes yet)", "text-slate-300 border-slate-500/40"] }[a.ai_status] || ["Deterministic", "text-slate-300 border-slate-600"];
  return (
    <GlassCard title="AI Risk Assessment" icon={BrainCircuit} testId="risk-panel"
      action={<Button size="sm" variant="outline" onClick={onRerun} disabled={rerunning} data-testid="rerun-analysis-btn">{rerunning ? <Spinner className="mr-1.5" /> : <RefreshCw className="mr-1.5 h-3.5 w-3.5" />}Re-run</Button>}>
      <div className="flex flex-wrap items-center gap-4">
        <div className={`grid h-20 w-20 place-items-center rounded-full border-4 ${c.risk_category === "high" ? "border-red-500" : c.risk_category === "medium" ? "border-amber-500" : "border-emerald-500"}`}>
          <span className="tnum text-2xl font-bold text-white" data-testid="risk-score-value">{a.risk_score}</span>
        </div>
        <div className="space-y-1.5">
          <RiskBadge risk={a.risk_category} />
          <div className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusTag[1]}`} data-testid="ai-status-tag">{statusTag[0]}</div>
          {a.confidence && <div className={`ml-1 inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${CONF_STYLE[a.confidence]}`} data-testid="risk-confidence-tag" title="How much evidence the score is based on">{a.confidence} confidence</div>}
          <div className="text-[11px] text-slate-500">Model {a.model_version}{a.llm_model ? ` · ${a.llm_model}` : ""} · {fmtDateTime(a.created_at)}</div>
        </div>
      </div>
      {a.ai_error && <p className="mt-3 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-200" data-testid="ai-fallback-msg">{a.ai_error} Previous assessments remain available; you can retry.</p>}
      <p className="mt-4 text-sm text-slate-300">{a.explanation}</p>
      <div className="mt-4 space-y-2">
        {Object.entries(a.contributions).sort((x, y) => y[1] - x[1]).map(([k, v]) => (
          <div key={k} className="text-xs">
            <div className="mb-1 flex justify-between text-slate-400"><span>{FACTOR_LABEL[k] || k} <span className="text-slate-600">(w {a.weights[k]})</span></span><span className="tnum text-slate-200">+{v}</span></div>
            <div className="h-1.5 rounded-full bg-slate-800"><div className="h-full rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-500" style={{ width: `${(v / (a.weights[k] || 1)) * 100}%` }} /></div>
            {a.factor_details?.[k]?.reason && <div className="mt-0.5 text-[10px] text-slate-500" data-testid={`factor-reason-${k}`}>{a.factor_details[k].reason}</div>}
          </div>
        ))}
      </div>
      <div className="mt-4 space-y-2 rounded-xl border border-violet-500/20 bg-violet-500/5 p-3 text-sm">
        <div><span className="label-xs">Recommended action</span><p className="text-slate-200">{a.recommended_action}</p></div>
        <div className="flex flex-wrap gap-4 text-xs"><span>Channel: <b className="text-slate-200">{label(a.recommended_channel)}</b></span><span>Next best: <b className="text-slate-200">{a.next_best_action}</b></span></div>
        {a.ai_recommendation && <div><span className="label-xs">AI suggestion</span><p className="text-slate-300">{a.ai_recommendation}</p></div>}
        {a.sentiment && <div className="text-xs text-slate-400">Sentiment: <b className="capitalize text-slate-200">{a.sentiment}</b> — {a.sentiment_reason}</div>}
        {a.ai_summary && <div className="text-xs text-slate-400">Summary: {a.ai_summary}</div>}
        {a.limitations && <div className="text-[11px] text-slate-500">Limitation: {a.limitations}</div>}
        <p className="text-[10px] text-slate-500">Sentiment alone is not proof of willingness or ability to pay. Decisions remain with staff.</p>
      </div>
    </GlassCard>
  );
}

function VisitRow({ v, onDone }) {
  const api = useApi();
  const gps = useGps();
  const [busy, setBusy] = useState(false);
  const geo = async (kind) => {
    setBusy(true);
    try {
      const pos = await gps.getOnce();
      await api.post(`/visits/${v.id}/${kind}`, { ...pos, outcome: kind === "checkout" ? "visited" : "", notes: "" });
      toast.success(kind === "checkin" ? "GPS check-in recorded" : "Visit completed");
      onDone();
    } catch (e) { toast.error(e.response ? apiError(e) : `${e.message}. Allow location access to check in.`); } finally { setBusy(false); }
  };
  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-white/5 py-2.5 text-sm" data-testid={`visit-row-${v.id}`}>
      <MapPin className="h-4 w-4 text-blue-400" />
      <div className="min-w-0 flex-1"><div className="text-slate-200">{fmtDateTime(v.scheduled_at)} · {v.address}</div><div className="text-xs text-slate-500">{v.purpose}{v.distance_km != null && ` · check-in ${v.distance_km} km from PIN centroid`}</div></div>
      <StatusBadge status={v.status} />
      {v.status === "scheduled" && <Button size="sm" variant="outline" disabled={busy} onClick={() => geo("checkin")} data-testid={`visit-checkin-${v.id}`}><LogIn className="mr-1 h-3.5 w-3.5" />GPS check-in</Button>}
      {v.status === "in_progress" && <Button size="sm" variant="outline" disabled={busy} onClick={() => geo("checkout")} data-testid={`visit-checkout-${v.id}`}><LogOut className="mr-1 h-3.5 w-3.5" />Check-out</Button>}
      {v.lat && <a className="text-xs text-sky-400" target="_blank" rel="noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${v.lat},${v.lng}`}><Navigation className="inline h-3 w-3" /> Navigate</a>}
    </li>
  );
}

function PromiseRow({ p, onDone }) {
  const api = useApi();
  const [confirm, setConfirm] = useState(null);
  const change = async () => {
    try { await api.patch(`/promises/${p.id}`, { status: confirm, reason: confirm === "broken" ? "Customer did not pay as promised" : "Cancelled by staff" }); toast.success(`Promise ${confirm}`); onDone(); }
    catch (e) { toast.error(apiError(e)); }
    setConfirm(null);
  };
  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-white/5 py-2.5 text-sm" data-testid={`ptp-row-${p.id}`}>
      <Handshake className="h-4 w-4 text-amber-400" />
      <div className="flex-1"><span className="tnum font-semibold">{inr(p.amount)}</span> by {fmtDate(p.promised_date)} <span className="text-xs text-slate-500">· follow-up {fmtDate(p.follow_up_date)} · by {p.created_by_name}</span></div>
      <StatusBadge status={p.status} />
      {p.status === "pending" && (<>
        <Button size="sm" variant="ghost" onClick={() => setConfirm("broken")} data-testid={`ptp-broken-${p.id}`}>Mark broken</Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm("cancelled")} data-testid={`ptp-cancel-${p.id}`}>Cancel</Button>
      </>)}
      <ConfirmDialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} title={`Mark promise as ${confirm}?`} destructive={confirm === "broken"}
        description={confirm === "broken" ? "The case will be flagged, managers notified and a new AI recommendation generated." : "The promise will be cancelled."} onConfirm={change} />
    </li>
  );
}

export default function CaseDetail() {
  const { id } = useParams();
  const api = useApi();
  const qc = useQueryClient();
  const { isManager } = useMe();
  const [mode, setMode] = useState(null);
  const [rerunning, setRerunning] = useState(false);
  const [receipt, setReceipt] = useState(null);
  const q = useQuery({ queryKey: ["case", id], queryFn: async () => (await api.get(`/cases/${id}`)).data, refetchInterval: useRealtimeInterval(20000) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["case", id] });
  if (q.isLoading) return <LoadingBlock rows={8} h="h-20" />;
  if (q.error) return <ErrorState message={apiError(q.error)} onRetry={q.refetch} />;
  const { case: c, loan, assessment, timeline, calls, visits, promises, payments, assignments } = q.data;
  const rerun = async () => { setRerunning(true); try { await api.post(`/cases/${id}/analyse`); toast.success("Risk re-assessed"); refresh(); } catch (e) { toast.error(apiError(e)); } finally { setRerunning(false); } };
  const remind = async () => { try { const r = (await api.post(`/cases/${id}/reminder`)).data; toast.success(r.message); refresh(); } catch (e) { toast.error(apiError(e)); } };
  const closed = ["recovered", "closed"].includes(c.status);
  const actions = [
    ["call", "Record Call", PhoneCall], ["note", "Add Note", StickyNote], ["visit", "Schedule Visit", CalendarPlus],
    ["ptp", "Promise-to-Pay", Handshake], ["payment", "Payment Link", Link2], ["status", "Update Status", ListOrdered],
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-white sm:text-3xl" data-testid="page-title">{c.customer_name}</h1>
            <RiskBadge risk={c.risk_category} score={c.risk_score} /><StatusBadge status={c.status} /><SampleBadge show={c.is_demo} />
            {c.flagged && <span className="flex items-center gap-1 rounded-full bg-red-500/15 px-2 py-0.5 text-[11px] font-semibold text-red-300" data-testid="case-flagged"><Flag className="h-3 w-3" />Flagged</span>}
          </div>
          <p className="mt-1 text-sm text-slate-400">{c.case_number} · {c.customer_code} · Loan <span className="font-mono">{c.loan_number}</span> · Agent: {c.assigned_agent_name || "Unassigned"}
            {isManager && <Link to={`/allocation?case=${c.id}`} className="ml-2 text-sky-400" data-testid="case-reassign-link"><Shuffle className="inline h-3 w-3" /> {c.assigned_agent_name ? "Reassign" : "Assign"}</Link>}</p>
        </div>
        <div className="grid grid-cols-3 gap-3 text-center">
          <div className="glass px-4 py-3"><div className="label-xs">Outstanding</div><div className="tnum text-lg font-bold text-white" data-testid="case-outstanding">{inr(c.outstanding)}</div></div>
          <div className="glass px-4 py-3"><div className="label-xs">Original</div><div className="tnum text-lg font-bold text-slate-300">{inr(c.original_outstanding)}</div></div>
          <div className="glass px-4 py-3"><div className="label-xs">DPD</div><div className="tnum text-lg font-bold text-amber-300">{c.dpd}</div></div>
        </div>
      </div>
      <div className="no-print flex flex-wrap gap-2" data-testid="case-actions-bar">
        <Button asChild className="bg-emerald-600 hover:bg-emerald-500"><a href={`tel:${c.phone}`} data-testid="call-customer-btn"><Phone className="mr-1.5 h-4 w-4" />Call {c.phone}</a></Button>
        {actions.map(([m, t, I]) => <Button key={m} variant="outline" disabled={closed && ["payment", "ptp"].includes(m)} onClick={() => setMode(m)} data-testid={`case-action-${m}`}><I className="mr-1.5 h-4 w-4" />{t}</Button>)}
        <Button variant="outline" onClick={remind} data-testid="case-action-reminder"><Send className="mr-1.5 h-4 w-4" />Send reminder</Button>
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <GlassCard title="Customer & Loan" testId="customer-details">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
              {[["Phone", <a href={`tel:${c.phone}`} className="text-sky-300"><Phone className="mr-1 inline h-3 w-3" />{c.phone}</a>], ["Email", <a href={`mailto:${c.email}`} className="break-all text-sky-300"><Mail className="mr-1 inline h-3 w-3" />{c.email}</a>],
                ["Location", <span><MapPin className="mr-1 inline h-3 w-3" />{c.city || "Unmapped"} ({c.pin_code}) · {c.geo_source === "mapbox" ? "address geocode" : "PIN-code estimate"}</span>],
                ...(c.geo_reason ? [["Location note", c.geo_reason]] : []),
                ...(c.address ? [["Customer address", c.address]] : []), ["SMS reminders", c.sms_opt_in ? "Customer opted in" : "Not opted in"],
                ["EMI due date", fmtDate(c.emi_due_date)], ["Missed EMIs", c.missed_emis],
                ["Payment history", <span className="font-mono text-xs">{c.payment_history || "—"}</span>], ["Broken promises", c.broken_promises], ["Follow-up", fmtDate(c.follow_up_date)], ["Loan outstanding", inr(loan?.outstanding)]].map(([k, v]) => (
                <div key={k}><dt className="label-xs">{k}</dt><dd className="mt-0.5 text-slate-200">{v}</dd></div>
              ))}
            </dl>
          </GlassCard>
          <GlassCard testId="case-tabs">
            <Tabs defaultValue="timeline">
              <TabsList className="flex h-auto flex-wrap bg-[#0b1024]">
                {[["timeline", `Timeline (${timeline.length})`], ["calls", `Calls (${calls.length})`], ["visits", `Visits (${visits.length})`], ["promises", `Promises (${promises.length})`], ["payments", `Payments (${payments.length})`], ...(isManager ? [["assign", "Assignments"]] : [])].map(([v, l]) => <TabsTrigger key={v} value={v} data-testid={`tab-${v}`}>{l}</TabsTrigger>)}
              </TabsList>
              <TabsContent value="timeline">
                <ol className="relative ml-2 mt-3 border-l border-violet-500/30">
                  {timeline.map((t) => (
                    <li key={t.id} className="mb-4 ml-5">
                      <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-violet-400 shadow-[0_0_8px_rgba(139,92,246,.8)]" />
                      <div className="text-sm text-slate-100">{t.title}</div>
                      {t.details?.text && <div className="text-xs text-slate-400">“{t.details.text}”</div>}
                      <div className="text-[11px] text-slate-500">{t.actor_name} · {fmtDateTime(t.created_at)}</div>
                    </li>
                  ))}
                </ol>
              </TabsContent>
              <TabsContent value="calls">
                {calls.length === 0 ? <EmptyState title="No calls logged" /> : <ul>{calls.map((cl) => <li key={cl.id} className="border-b border-white/5 py-2.5 text-sm"><div className="flex justify-between"><span className="font-semibold">{label(cl.outcome)}</span><span className="text-xs text-slate-500">{fmtDateTime(cl.created_at)} · {cl.agent_name}</span></div>{cl.notes && <p className="text-xs text-slate-400">{cl.notes}</p>}</li>)}</ul>}
              </TabsContent>
              <TabsContent value="visits">{visits.length === 0 ? <EmptyState title="No visits" /> : <ul>{visits.map((v) => <VisitRow key={v.id} v={v} onDone={refresh} />)}</ul>}</TabsContent>
              <TabsContent value="promises">{promises.length === 0 ? <EmptyState title="No promises" /> : <ul>{promises.map((p) => <PromiseRow key={p.id} p={p} onDone={refresh} />)}</ul>}</TabsContent>
              <TabsContent value="payments">
                {payments.length === 0 ? <EmptyState title="No payments" /> : (
                  <ul>{payments.map((p) => (
                    <li key={p.id} className="flex flex-wrap items-center gap-3 border-b border-white/5 py-2.5 text-sm" data-testid={`payment-row-${p.transaction_id}`}>
                      <span className="font-mono text-xs text-slate-300">{p.transaction_id}</span><span className="tnum font-semibold">{inr(p.amount)}</span><StatusBadge status={p.status} />
                      <span className="flex items-center gap-1 text-[10px] uppercase text-amber-300"><FlaskConical className="h-3 w-3" />{p.mode === "demo_seed" ? "sample data" : "sandbox"}</span>
                      <span className="flex-1 text-xs text-slate-500">{label(p.channel)} · {fmtDateTime(p.payment_date || p.created_at)}</span>
                      {["successful", "refunded"].includes(p.status) && <Button size="sm" variant="ghost" onClick={() => setReceipt(p.id)} data-testid={`receipt-btn-${p.transaction_id}`}><Receipt className="mr-1 h-3.5 w-3.5" />Receipt</Button>}
                    </li>))}</ul>
                )}
              </TabsContent>
              {isManager && <TabsContent value="assign">{assignments.length === 0 ? <EmptyState title="No assignment history" /> : <ul>{assignments.map((a) => <li key={a.id} className="border-b border-white/5 py-2.5 text-sm"><History className="mr-1 inline h-3.5 w-3.5 text-slate-500" />{a.previous_agent_name || "Unassigned"} → <b>{a.new_agent_name}</b> <span className="text-xs text-slate-500">· by {a.assigned_by_name} · {fmtDateTime(a.created_at)} · {a.source}{a.reason && ` · “${a.reason}”`}</span></li>)}</ul>}</TabsContent>}
            </Tabs>
          </GlassCard>
        </div>
        <RiskPanel a={assessment} c={c} onRerun={rerun} rerunning={rerunning} />
      </div>
      {mode && <CaseActionDialog open onOpenChange={(o) => !o && setMode(null)} mode={mode} caseData={c} onDone={refresh} />}
      {receipt && <ReceiptDialog paymentId={receipt} onClose={() => setReceipt(null)} />}
    </div>
  );
}
