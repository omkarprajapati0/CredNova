import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Users, Pencil, UserPlus, Ban } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { GlassCard, PageHeader, LoadingBlock, ErrorState, EmptyState, Field, SampleBadge } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { inrShort } from "@/lib/format";
import { useMe } from "@/context/AppContext";

function EditAgent({ agent, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const [f, setF] = useState({ pin_codes: agent.pin_codes.join(", "), city: agent.city, capacity: agent.capacity, available: agent.available });
  const [err, setErr] = useState("");
  const save = async () => {
    const pins = f.pin_codes.split(/[\s,]+/).filter(Boolean);
    if (pins.some((p) => !/^\d{6}$/.test(p))) return setErr("Each PIN code must be 6 digits");
    if (!(Number(f.capacity) >= 1 && Number(f.capacity) <= 200)) return setErr("Capacity must be 1–200");
    try { await api.put(`/agents/${agent.id}`, { ...f, pin_codes: pins, capacity: Number(f.capacity) }); toast.success("Agent updated"); qc.invalidateQueries(); onClose(); }
    catch (e) { toast.error(apiError(e)); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="border-slate-700 bg-[#0d1329]" data-testid="edit-agent-dialog">
        <DialogHeader><DialogTitle>Edit {agent.name}</DialogTitle><DialogDescription>Coverage and capacity drive allocation recommendations.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Covered PIN codes (comma separated)" error={err}><Input value={f.pin_codes} onChange={(e) => setF({ ...f, pin_codes: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="agent-pins-input" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Area / city"><Input value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="agent-city-input" /></Field>
            <Field label="Capacity (active cases)"><Input type="number" value={f.capacity} onChange={(e) => setF({ ...f, capacity: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="agent-capacity-input" /></Field>
          </div>
          <label className="flex items-center gap-3 text-sm"><Switch checked={f.available} onCheckedChange={(v) => setF({ ...f, available: v })} data-testid="agent-available-switch" />Available for new cases</label>
        </div>
        <DialogFooter><Button variant="ghost" onClick={onClose}>Cancel</Button><Button onClick={save} className="bg-violet-600 hover:bg-violet-500" data-testid="agent-save-btn">Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ApproveDialog({ user, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const [f, setF] = useState({ pin_codes: "", city: "", capacity: 25 });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const approve = async () => {
    const pins = f.pin_codes.split(/[\s,]+/).filter(Boolean);
    if (!pins.length) return setErr("Add at least one PIN code this agent covers");
    if (pins.some((p) => !/^\d{6}$/.test(p))) return setErr("Each PIN code must be 6 digits");
    if (!(Number(f.capacity) >= 1 && Number(f.capacity) <= 200)) return setErr("Capacity must be 1–200");
    setBusy(true);
    try {
      await api.post(`/signups/${user.user_id}/approve-agent`, { pin_codes: pins, city: f.city.trim(), capacity: Number(f.capacity), available: true });
      toast.success(`${user.name} is now a Field Agent`); qc.invalidateQueries(); onClose();
    } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="border-slate-700 bg-[#0d1329]" data-testid="approve-agent-dialog">
        <DialogHeader><DialogTitle>Approve {user.name} as Agent</DialogTitle><DialogDescription>{user.email} · Their area decides which cases are recommended to them.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Covered PIN codes (comma separated)" error={err}><Input value={f.pin_codes} placeholder="400601, 400602" onChange={(e) => setF({ ...f, pin_codes: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="approve-pins-input" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Area / city"><Input value={f.city} placeholder="Thane" onChange={(e) => setF({ ...f, city: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="approve-city-input" /></Field>
            <Field label="Capacity (active cases)"><Input type="number" value={f.capacity} onChange={(e) => setF({ ...f, capacity: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="approve-capacity-input" /></Field>
          </div>
        </div>
        <DialogFooter><Button variant="ghost" onClick={onClose}>Cancel</Button><Button disabled={busy} onClick={approve} className="bg-violet-600 hover:bg-violet-500" data-testid="approve-confirm-btn">Approve as Agent</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RejectDialog({ user, onClose }) {
  const api = useApi();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const reject = async () => {
    setBusy(true);
    try {
      await api.post(`/signups/${user.user_id}/reject`, { reason: reason.trim() });
      toast.success(`${user.name}'s request was declined`); qc.invalidateQueries(); onClose();
    } catch (e) { toast.error(apiError(e)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="border-slate-700 bg-[#0d1329]" data-testid="reject-signup-dialog">
        <DialogHeader><DialogTitle>Decline {user.name}?</DialogTitle>
          <DialogDescription>{user.email} will be removed from the waiting list and keep no access. They see a "request declined" message and get an email. A Level 2 manager can still give them a role later in Settings → Users & roles.</DialogDescription></DialogHeader>
        <Field label="Reason (optional, shown to them)"><Textarea value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Not part of our team" className="border-slate-700 bg-[#0b1024]" data-testid="reject-reason-input" /></Field>
        <DialogFooter><Button variant="ghost" onClick={onClose} data-testid="reject-cancel-btn">Cancel</Button>
          <Button disabled={busy} onClick={reject} className="bg-red-600 hover:bg-red-500" data-testid="reject-confirm-btn">Decline request</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function PendingSignups() {
  const api = useApi();
  const qc = useQueryClient();
  const { isL2 } = useMe();
  const [pick, setPick] = useState(null);
  const [busy, setBusy] = useState("");
  const [confirmMgr, setConfirmMgr] = useState(null);
  const [rejecting, setRejecting] = useState(null);
  const q = useQuery({ queryKey: ["signups"], queryFn: async () => (await api.get("/signups")).data });
  const approveManager = async (u) => {
    setBusy(u.user_id);
    try { await api.post(`/signups/${u.user_id}/approve-manager`); toast.success(`${u.name} is now a Manager (Level 1)`); qc.invalidateQueries(); setConfirmMgr(null); }
    catch (e) { toast.error(apiError(e)); }
    setBusy("");
  };
  return (
    <GlassCard icon={UserPlus} title={`Waiting for approval${q.data?.length ? ` (${q.data.length})` : ""}`} testId="pending-signups-card" className="mb-6">
      <p className="mb-3 text-xs text-slate-400">People who signed up get no access until they are approved. Approving an agent asks for the PIN codes and city they cover, so cases can be allocated to them straight away. Manager access can only be approved or declined by a Level 2 manager. Reject turns away people you don't recognise.</p>
      {q.isLoading ? <LoadingBlock rows={2} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.length === 0 ? <EmptyState title="No one is waiting" /> : (
        <div className="divide-y divide-white/5">{q.data.map((u) => (
          <div key={u.user_id} className="flex flex-wrap items-center justify-between gap-3 py-3" data-testid={`signup-row-${u.email}`}>
            <div>
              <div className="flex items-center gap-2 font-semibold text-slate-100">{u.name}
                <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${u.requested_role === "manager" ? "bg-violet-500/15 text-violet-300" : "bg-sky-500/15 text-sky-300"}`} data-testid={`signup-wants-${u.email}`}>
                  Wants {u.requested_role === "manager" ? "Manager" : "Field Agent"} access
                </span>
              </div>
              <div className="text-xs text-slate-500">{u.email}</div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {isL2 && <Button size="sm" variant={u.requested_role === "manager" ? "default" : "outline"} disabled={busy === u.user_id} onClick={() => setConfirmMgr(u)}
                className={u.requested_role === "manager" ? "bg-violet-600 hover:bg-violet-500" : "border-slate-700"} data-testid={`approve-manager-${u.email}`}>Approve as Manager</Button>}
              {!isL2 && u.requested_role === "manager" && <span className="text-[11px] text-slate-500">Needs a Level 2 manager for manager access</span>}
              <Button size="sm" variant={u.requested_role === "manager" ? "outline" : "default"} onClick={() => setPick(u)}
                className={u.requested_role === "manager" ? "border-slate-700" : "bg-violet-600 hover:bg-violet-500"} data-testid={`approve-agent-${u.email}`}>Approve as Agent</Button>
              {(isL2 || u.requested_role !== "manager") && (
                <Button size="sm" variant="ghost" onClick={() => setRejecting(u)} className="text-red-300 hover:bg-red-500/10 hover:text-red-200" data-testid={`reject-signup-${u.email}`}><Ban className="mr-1 h-3.5 w-3.5" />Reject</Button>
              )}
            </div>
          </div>))}</div>
      )}
      {pick && <ApproveDialog user={pick} onClose={() => setPick(null)} />}
      {rejecting && <RejectDialog user={rejecting} onClose={() => setRejecting(null)} />}
      {confirmMgr && (
        <Dialog open onOpenChange={(o) => !o && setConfirmMgr(null)}>
          <DialogContent className="border-slate-700 bg-[#0d1329]" data-testid="approve-manager-dialog">
            <DialogHeader><DialogTitle>Approve {confirmMgr.name} as Manager?</DialogTitle>
              <DialogDescription>{confirmMgr.email} will get Manager · Level 1 access: dashboards, uploads, allocation, analytics, reports and audit logs. You can change the role later in Settings → Users & roles.</DialogDescription></DialogHeader>
            <DialogFooter><Button variant="ghost" onClick={() => setConfirmMgr(null)} data-testid="approve-manager-cancel-btn">Cancel</Button>
              <Button disabled={busy === confirmMgr.user_id} onClick={() => approveManager(confirmMgr)} className="bg-violet-600 hover:bg-violet-500" data-testid="approve-manager-confirm-btn">Approve as Manager</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </GlassCard>
  );
}

export default function Agents() {
  const api = useApi();
  const [edit, setEdit] = useState(null);
  const q = useQuery({ queryKey: ["agents"], queryFn: async () => (await api.get("/agents")).data });
  return (
    <div>
      <PageHeader title="Agents" subtitle="Field team coverage, workload and performance. Approve new sign-ups here to add them as agents." />
      <PendingSignups />
      <GlassCard icon={Users} title="Field team" testId="agents-table">
        {q.isLoading ? <LoadingBlock rows={5} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.length === 0 ? <EmptyState title="No agents yet" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-sm">
            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500"><th className="py-2">Agent</th><th>Coverage</th><th className="text-right">Workload</th><th className="text-right">Outstanding</th><th className="text-right">Recovered</th><th className="text-right">Collection</th><th className="text-right">Calls</th><th className="text-right">Visits</th><th>Status</th><th /></tr></thead>
            <tbody>{q.data.map((a) => (
              <tr key={a.id} className="border-t border-white/5" data-testid={`agent-row-${a.id}`}>
                <td className="py-3"><div className="font-semibold text-slate-100">{a.name} <SampleBadge show={a.is_demo && !a.user_id} /></div><div className="text-[11px] text-slate-500">{a.user_id ? "Linked login" : "No login linked"} · {a.city}</div></td>
                <td className="max-w-[200px] text-xs text-slate-400">{a.pin_codes.join(", ") || "—"}</td>
                <td className="tnum text-right">{a.active_cases || 0}/{a.capacity}</td><td className="tnum text-right">{inrShort(a.outstanding)}</td><td className="tnum text-right text-emerald-300">{inrShort(a.recovered)}</td>
                <td className="tnum text-right font-semibold">{a.collection_rate || 0}%</td><td className="tnum text-right">{a.calls || 0}</td><td className="tnum text-right">{a.visits || 0}</td>
                <td>{a.available ? <span className="text-xs text-emerald-300">Available</span> : <span className="text-xs text-red-300">Unavailable</span>}</td>
                <td className="text-right"><Button size="icon" variant="ghost" onClick={() => setEdit(a)} aria-label="Edit agent" data-testid={`agent-edit-${a.id}`}><Pencil className="h-4 w-4" /></Button></td>
              </tr>))}</tbody></table></div>
        )}
      </GlassCard>
      {edit && <EditAgent agent={edit} onClose={() => setEdit(null)} />}
    </div>
  );
}
