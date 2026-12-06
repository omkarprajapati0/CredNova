import { useEffect, useState } from "react";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { Copy, ExternalLink, FlaskConical } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Field, Spinner } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { postOrQueue } from "@/lib/offlineQueue";
import { inr, todayISO, addDaysISO, label } from "@/lib/format";
import { useMe } from "@/context/AppContext";

const TITLES = { call: "Record call outcome", note: "Add customer note", visit: "Schedule field visit", ptp: "Record Promise-to-Pay",
  payment: "Share payment link", status: "Update recovery status" };
const OUTCOMES = ["connected", "not_answered", "busy", "promise_to_pay", "refused", "wrong_number"];
const AGENT_STATUSES = ["contacted", "follow_up", "escalated"];
const ALL_STATUSES = ["new", "assigned", "contacted", "follow_up", "promise_to_pay", "partially_paid", "escalated", "closed"];

const sel = "h-10 border-slate-700 bg-[#0b1024]";

function CallForm({ f, set, errors }) {
  return (
    <>
      <Field label="Outcome" error={errors.outcome}>
        <Select value={f.outcome} onValueChange={(v) => set({ outcome: v })}>
          <SelectTrigger className={sel} data-testid="call-outcome-select"><SelectValue placeholder="Select outcome" /></SelectTrigger>
          <SelectContent>{OUTCOMES.map((o) => <SelectItem key={o} value={o} data-testid={`call-outcome-${o}`}>{o === "refused" ? "Refused to pay" : label(o)}</SelectItem>)}</SelectContent>
        </Select>
      </Field>
      <Field label="Notes (used for AI sentiment analysis)"><Textarea value={f.notes} onChange={(e) => set({ notes: e.target.value })} maxLength={1000} data-testid="call-notes-input" className="border-slate-700 bg-[#0b1024]" /></Field>
      <Field label="Follow-up date (optional)" error={errors.follow_up_date}>
        <Input type="date" min={todayISO()} max={addDaysISO(90)} value={f.follow_up_date} onChange={(e) => set({ follow_up_date: e.target.value })} data-testid="call-followup-input" className={sel} />
      </Field>
    </>
  );
}

function PtpForm({ f, set, errors, outstanding }) {
  return (
    <>
      <Field label={`Promised amount (max ${inr(outstanding)})`} error={errors.amount}>
        <Input type="number" min="1" step="1" value={f.amount} onChange={(e) => set({ amount: e.target.value })} data-testid="ptp-amount-input" className={sel} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Promised date" error={errors.promised_date}><Input type="date" min={todayISO()} max={addDaysISO(60)} value={f.promised_date} onChange={(e) => set({ promised_date: e.target.value })} data-testid="ptp-date-input" className={sel} /></Field>
        <Field label="Follow-up date" error={errors.follow_up_date}><Input type="date" min={todayISO()} max={f.promised_date || addDaysISO(60)} value={f.follow_up_date} onChange={(e) => set({ follow_up_date: e.target.value })} data-testid="ptp-followup-input" className={sel} /></Field>
      </div>
      <Field label="Notes"><Textarea value={f.notes} onChange={(e) => set({ notes: e.target.value })} maxLength={500} data-testid="ptp-notes-input" className="border-slate-700 bg-[#0b1024]" /></Field>
    </>
  );
}

function validate(mode, f, outstanding) {
  const e = {};
  if (mode === "call" && !f.outcome) e.outcome = "Choose a call outcome";
  if (mode === "note" && (f.text || "").trim().length < 2) e.text = "Write at least 2 characters";
  if (mode === "visit") {
    if (!f.scheduled_at) e.scheduled_at = "Pick a date and time";
    else if (new Date(f.scheduled_at) < new Date(new Date().toDateString())) e.scheduled_at = "Visit cannot be in the past";
  }
  if (mode === "ptp" || mode === "payment") {
    const a = Number(f.amount);
    if (!a || a <= 0) e.amount = "Enter an amount greater than 0";
    else if (a > outstanding) e.amount = "Amount cannot exceed the outstanding balance";
  }
  if (mode === "ptp") {
    if (!f.promised_date) e.promised_date = "Pick the promised date";
    else if (f.promised_date < todayISO() || f.promised_date > addDaysISO(60)) e.promised_date = "Must be within the next 60 days";
    if (f.follow_up_date && f.promised_date && f.follow_up_date > f.promised_date) e.follow_up_date = "Must be on or before the promised date";
  }
  if (mode === "status" && !f.status) e.status = "Choose a status";
  return e;
}

const EMPTY = { outcome: "", notes: "", follow_up_date: "", text: "", scheduled_at: "", address: "", purpose: "", amount: "", promised_date: "", status: "", note: "", channel: "digital" };

export default function CaseActionDialog({ open, onOpenChange, mode, caseData, cases = [], onDone }) {
  const api = useApi();
  const qc = useQueryClient();
  const { isManager } = useMe();
  const [f, setF] = useState(EMPTY);
  const [pickId, setPickId] = useState("");
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [link, setLink] = useState(null);
  const c = caseData || cases.find((x) => x.id === pickId);

  useEffect(() => { if (open) { setF(EMPTY); setErrors({}); setLink(null); setPickId(""); } }, [open, mode]);
  const set = (p) => setF((x) => ({ ...x, ...p }));

  const submit = async () => {
    if (!c) return setErrors({ case: "Select a case first" });
    const e = validate(mode, f, c.outstanding);
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      let res;
      if (mode === "call") res = await postOrQueue(api, `/cases/${c.id}/calls`, { outcome: f.outcome, notes: f.notes, follow_up_date: f.follow_up_date });
      if (mode === "note") res = await postOrQueue(api, `/cases/${c.id}/notes`, { text: f.text });
      if (mode === "visit") res = await postOrQueue(api, `/cases/${c.id}/visits`, { scheduled_at: f.scheduled_at, address: f.address, purpose: f.purpose });
      if (mode === "ptp") res = await postOrQueue(api, `/cases/${c.id}/promises`, { amount: Number(f.amount), promised_date: f.promised_date, follow_up_date: f.follow_up_date, notes: f.notes });
      if (mode === "status") res = (await api.patch(`/cases/${c.id}/status`, { status: f.status, note: f.note })).data;
      if (mode === "payment") {
        res = (await api.post(`/cases/${c.id}/payments`, { amount: Number(f.amount), channel: f.channel })).data;
        setLink(`${window.location.origin}${res.pay_path}`);
      }
      if (res?.queued) toast.message("You're offline – saved to the sync queue");
      else if (res?.duplicate) toast.message("Already recorded");
      else toast.success(mode === "payment" ? "Payment link created (sandbox)" : "Saved");
      qc.invalidateQueries();
      onDone?.(res);
      if (mode !== "payment") onOpenChange(false);
      if (mode === "call" && f.outcome === "promise_to_pay" && !res?.queued) toast.message("Now record the Promise-to-Pay details", { description: "Use the Promise-to-Pay action on this case." });
    } catch (err) {
      toast.error(apiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto border-slate-700 bg-[#0d1329] sm:max-w-lg" data-testid={`action-dialog-${mode}`}>
        <DialogHeader>
          <DialogTitle>{TITLES[mode]}</DialogTitle>
          <DialogDescription>{c ? `${c.case_number} · ${c.customer_name} · ${inr(c.outstanding)} outstanding` : "Choose one of your cases"}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {!caseData && (
            <Field label="Case" error={errors.case}>
              <Select value={pickId} onValueChange={setPickId}>
                <SelectTrigger className={sel} data-testid="action-case-select"><SelectValue placeholder="Select case" /></SelectTrigger>
                <SelectContent>{cases.map((x) => <SelectItem key={x.id} value={x.id}>{x.case_number} · {x.customer_name}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
          )}
          {mode === "call" && <CallForm f={f} set={set} errors={errors} />}
          {mode === "note" && <Field label="Note" error={errors.text}><Textarea rows={5} value={f.text} onChange={(e) => set({ text: e.target.value })} maxLength={2000} data-testid="note-text-input" className="border-slate-700 bg-[#0b1024]" /></Field>}
          {mode === "visit" && (
            <>
              <Field label="Date & time" error={errors.scheduled_at}><Input type="datetime-local" min={`${todayISO()}T00:00`} value={f.scheduled_at} onChange={(e) => set({ scheduled_at: e.target.value })} data-testid="visit-datetime-input" className={sel} /></Field>
              <Field label="Address / landmark" hint={c?.city ? `Defaults to ${c.city}` : ""}><Input value={f.address} onChange={(e) => set({ address: e.target.value })} maxLength={300} data-testid="visit-address-input" className={sel} /></Field>
              <Field label="Purpose"><Input value={f.purpose} onChange={(e) => set({ purpose: e.target.value })} maxLength={300} data-testid="visit-purpose-input" className={sel} /></Field>
            </>
          )}
          {mode === "ptp" && c && <PtpForm f={f} set={set} errors={errors} outstanding={c.outstanding} />}
          {mode === "status" && (
            <>
              <Field label="New status" error={errors.status}>
                <Select value={f.status} onValueChange={(v) => set({ status: v })}>
                  <SelectTrigger className={sel} data-testid="status-select"><SelectValue placeholder="Select status" /></SelectTrigger>
                  <SelectContent>{(isManager ? ALL_STATUSES : AGENT_STATUSES).map((s) => <SelectItem key={s} value={s} data-testid={`status-option-${s}`}>{label(s)}</SelectItem>)}</SelectContent>
                </Select>
              </Field>
              <Field label="Reason / note"><Textarea value={f.note} onChange={(e) => set({ note: e.target.value })} maxLength={500} data-testid="status-note-input" className="border-slate-700 bg-[#0b1024]" /></Field>
              <p className="text-[11px] text-slate-500">"Recovered" is set automatically once verified payments clear the balance.</p>
            </>
          )}
          {mode === "payment" && !link && (
            <>
              <div className="flex gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                <FlaskConical className="h-4 w-4 shrink-0" />SANDBOX SIMULATION – no real money moves. The link opens RecoverIQ's simulated gateway; the balance updates only after the signed webhook is verified on the server.
              </div>
              <Field label="Amount" error={errors.amount}><Input type="number" min="1" value={f.amount} onChange={(e) => set({ amount: e.target.value })} data-testid="payment-amount-input" className={sel} /></Field>
              <Field label="Channel">
                <Select value={f.channel} onValueChange={(v) => set({ channel: v })}>
                  <SelectTrigger className={sel} data-testid="payment-channel-select"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="digital">Digital (sent remotely)</SelectItem><SelectItem value="field">Field (shared during visit)</SelectItem></SelectContent>
                </Select>
              </Field>
            </>
          )}
          {link && (
            <div className="space-y-3" data-testid="payment-link-result">
              <p className="text-sm text-slate-300">Share this sandbox link with the customer. Status stays <b>Pending</b> until verified.</p>
              <div className="flex gap-2">
                <Input readOnly value={link} className={sel} data-testid="payment-link-value" />
                <Button size="icon" variant="outline" onClick={() => { navigator.clipboard?.writeText(link); toast.success("Link copied"); }} data-testid="payment-link-copy" aria-label="Copy link"><Copy className="h-4 w-4" /></Button>
                <Button size="icon" variant="outline" asChild aria-label="Open link"><a href={link} target="_blank" rel="noreferrer" data-testid="payment-link-open"><ExternalLink className="h-4 w-4" /></a></Button>
              </div>
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} data-testid="action-cancel-btn">{link ? "Close" : "Cancel"}</Button>
          {!link && <Button onClick={submit} disabled={busy} className="bg-violet-600 hover:bg-violet-500" data-testid="action-submit-btn">{busy && <Spinner className="mr-2" />}Save</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
