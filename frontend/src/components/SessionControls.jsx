import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { MonitorSmartphone, ShieldCheck, LogOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { GlassCard, LoadingBlock, ErrorState, EmptyState, ConfirmDialog } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { useMe } from "@/context/AppContext";
import { fmtDateTime } from "@/lib/format";

const ROLE = { manager_l2: "Manager L2", manager_l1: "Manager L1", agent: "Agent", pending: "Pending" };

export function MySessions() {
  const api = useApi();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const q = useQuery({ queryKey: ["my-sessions"], queryFn: async () => (await api.get("/me/sessions")).data });
  const others = (q.data || []).filter((s) => !s.current && !s.revoked);
  const signOutOthers = async () => {
    setBusy(true);
    try { const r = (await api.post("/me/sessions/revoke-others")).data; toast.success(`Signed out ${r.revoked} other session(s)`); qc.invalidateQueries({ queryKey: ["my-sessions"] }); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <GlassCard title="Where you're signed in" icon={MonitorSmartphone} testId="my-sessions-card"
      action={others.length > 0 && <Button size="sm" variant="outline" disabled={busy} onClick={signOutOthers} className="border-slate-700" data-testid="revoke-other-sessions-btn"><LogOut className="mr-1 h-3.5 w-3.5" />Sign out other devices</Button>}>
      {q.isLoading ? <LoadingBlock rows={2} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.length === 0 ? <EmptyState title="No sessions recorded yet" /> : (
        <ul className="divide-y divide-white/5 text-sm">{q.data.map((s) => (
          <li key={s.sid} className="flex flex-wrap items-center justify-between gap-2 py-2" data-testid={`my-session-${s.sid}`}>
            <div><div className="text-slate-100">{s.device}{s.current && <span className="ml-2 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">this device</span>}{s.revoked && <span className="ml-2 rounded-full bg-slate-600/30 px-2 py-0.5 text-[10px] text-slate-400">signed out</span>}</div>
              <div className="text-xs text-slate-500">IP {s.ip || "unknown"} · signed in {fmtDateTime(s.first_seen_at)} · last active {fmtDateTime(s.last_seen_at)}</div></div>
          </li>))}</ul>
      )}
    </GlassCard>
  );
}

export function SessionsAdmin() {
  const api = useApi();
  const qc = useQueryClient();
  const { me, isL2 } = useMe();
  const [ended, setEnded] = useState(false);
  const [confirm, setConfirm] = useState(null); // {type:'one'|'all', s}
  const q = useQuery({ queryKey: ["sessions-admin", ended], queryFn: async () => (await api.get("/security/sessions", { params: { include_ended: ended } })).data, refetchInterval: 30000 });
  const run = async () => {
    const { type, s } = confirm;
    try {
      if (type === "one") await api.post(`/security/sessions/${s.sid}/revoke`, { reason: "" });
      else { const r = (await api.post(`/security/users/${s.user_id}/revoke-all`, { reason: "" })).data; toast.info(`${r.revoked} session(s) ended`); }
      toast.success(`${s.name || s.email} was signed out`);
      qc.invalidateQueries({ queryKey: ["sessions-admin"] });
    } catch (e) { toast.error(apiError(e)); }
    setConfirm(null);
  };
  return (
    <GlassCard title="Sign-in activity & sessions" icon={ShieldCheck} testId="sessions-admin-card"
      action={<label className="flex items-center gap-2 text-xs text-slate-400"><Switch checked={ended} onCheckedChange={setEnded} data-testid="sessions-include-ended" />Show signed-out (30 days)</label>}>
      <p className="mb-3 text-xs text-slate-400">Every sign-in is recorded with device and IP. Signing someone out ends that session within seconds; they must sign in again. {isL2 ? "You can sign out anyone." : "Level 1 managers can sign out agents."}</p>
      {q.isLoading ? <LoadingBlock rows={3} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.length === 0 ? <EmptyState title="No active sessions" /> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-sm" data-testid="sessions-table">
          <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500"><th className="py-2">User</th><th>Device</th><th>IP</th><th>Signed in</th><th>Last active</th><th /></tr></thead>
          <tbody>{q.data.map((s) => {
            const canAct = isL2 || ["agent", "pending"].includes(s.role) || s.user_id === me.user_id;
            return (
              <tr key={s.sid} className="border-t border-white/5" data-testid={`session-row-${s.sid}`}>
                <td className="py-2"><div className="text-slate-100">{s.name || s.email}{s.current && <span className="ml-1 text-[10px] text-emerald-300">(you, this device)</span>}</div><div className="text-[11px] text-slate-500">{s.email} · {ROLE[s.role] || s.role}</div></td>
                <td className="text-xs text-slate-300">{s.device}</td>
                <td className="tnum text-xs text-slate-400">{s.ip || "—"}</td>
                <td className="text-xs text-slate-400">{fmtDateTime(s.first_seen_at)}</td>
                <td className="text-xs text-slate-400">{s.revoked ? <span className="text-slate-500">signed out{s.revoked_by ? ` by ${s.revoked_by}` : ""}</span> : fmtDateTime(s.last_seen_at)}</td>
                <td className="whitespace-nowrap text-right">
                  {!s.revoked && !s.current && canAct && <Button size="sm" variant="ghost" className="text-red-300 hover:bg-red-500/10" onClick={() => setConfirm({ type: "one", s })} data-testid={`session-revoke-${s.sid}`}>Sign out</Button>}
                  {!s.revoked && canAct && s.user_id !== me.user_id && <Button size="sm" variant="ghost" className="text-red-300 hover:bg-red-500/10" onClick={() => setConfirm({ type: "all", s })} data-testid={`session-revoke-all-${s.sid}`}>Everywhere</Button>}
                </td>
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
      <ConfirmDialog open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} destructive
        title={confirm?.type === "all" ? `Sign ${confirm?.s.name || confirm?.s.email} out everywhere?` : `Sign out this session?`}
        description={confirm?.type === "all" ? "Ends every session this person has. They can sign in again unless you also change their role." : `${confirm?.s.device || ""} · IP ${confirm?.s.ip || "unknown"}. The person must sign in again on that device.`}
        confirmText="Sign out" onConfirm={run} />
    </GlassCard>
  );
}
