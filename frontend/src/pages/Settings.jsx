import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useClerk } from "@clerk/react";
import { toast } from "sonner";
import { UserCircle, Bell, KeyRound, SlidersHorizontal, Users, Database } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { GlassCard, PageHeader, Field, LoadingBlock, ConfirmDialog, Spinner } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { useMe } from "@/context/AppContext";
import { fmtDate, label } from "@/lib/format";
import { getTheme, useTheme } from "@/lib/theme";
import { MySessions, SessionsAdmin } from "@/components/SessionControls";

const RISK_LABELS = {
  dpd: "Days past due", recent_misses: "Recent missed EMIs", payment_history: "Payment track record", promise_reliability: "Promise reliability",
  contactability: "Reachability", willingness: "Willingness to engage", repayment_progress: "Repayment progress", exposure: "Amount at stake",
  dpd_full: "Dpd full (days)", amount_cap: "Amount cap (₹)", recent_window: "Recent window (EMIs)", recency_decay: "Recency decay (0.05–1)",
};

function Profile() {
  const api = useApi();
  const { me, refetch, isAgent } = useMe();
  const { openUserProfile } = useClerk();
  const [f, setF] = useState({ name: me.name, phone: me.phone || "", notify_email: me.notify_email ?? true, notify_inapp: me.notify_inapp ?? true, theme: getTheme() });
  const [err, setErr] = useState({});
  const [avail, setAvail] = useState(me.agent?.available ?? true);
  const [theme, setTheme] = useTheme();
  const changeTheme = async (v) => {
    setTheme(v);
    setF((x) => ({ ...x, theme: v }));
    try { await api.put("/me", { ...f, theme: v }); toast.success(v === "light" ? "Light mode on" : "Dark mode on"); } catch (x) { toast.error(apiError(x)); }
  };
  const save = async () => {
    const e = {};
    if (f.name.trim().length < 2) e.name = "At least 2 characters";
    if (f.phone && !/^\+?\d{10,13}$/.test(f.phone)) e.phone = "10–13 digits";
    setErr(e);
    if (Object.keys(e).length) return;
    try { await api.put("/me", { ...f, theme }); toast.success("Profile saved"); refetch(); } catch (x) { toast.error(apiError(x)); }
  };
  const toggleAvail = async (v) => { setAvail(v); try { await api.post("/agents/me/availability", { available: v }); toast.success(v ? "You're available for new cases" : "Marked unavailable"); } catch (x) { toast.error(apiError(x)); } };
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <GlassCard title="Profile" icon={UserCircle} testId="profile-card">
        <div className="space-y-3">
          <Field label="Full name" error={err.name}><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="profile-name-input" /></Field>
          <Field label="Phone" error={err.phone}><Input type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} className="h-10 border-slate-700 bg-[#0b1024]" data-testid="profile-phone-input" /></Field>
          <Field label="Email" hint="Managed by your sign-in account"><Input value={me.email} disabled className="h-10 border-slate-700 bg-[#0b1024]" /></Field>
          <Field label="Role" hint="Only a Level 2 manager can change roles"><Input value={me.role_label} disabled className="h-10 border-slate-700 bg-[#0b1024]" data-testid="profile-role" /></Field>
          <Button onClick={save} className="bg-violet-600 hover:bg-violet-500" data-testid="profile-save-btn">Save profile</Button>
        </div>
      </GlassCard>
      <div className="space-y-4">
        <GlassCard title="Notifications & preferences" icon={Bell} testId="prefs-card">
          <div className="space-y-3 text-sm">
            <label className="flex items-center justify-between">In-app notifications<Switch checked={f.notify_inapp} onCheckedChange={(v) => setF({ ...f, notify_inapp: v })} data-testid="pref-inapp-switch" /></label>
            <label className="flex items-center justify-between">Email alerts (assignments, payments, broken promises)<Switch checked={f.notify_email} onCheckedChange={(v) => setF({ ...f, notify_email: v })} data-testid="pref-email-switch" /></label>
            <Field label="Theme">
              <Select value={theme} onValueChange={changeTheme}>
                <SelectTrigger className="h-10 border-slate-700 bg-[#0b1024]" data-testid="pref-theme-select"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="dark">Dark (navy)</SelectItem><SelectItem value="light">Light</SelectItem></SelectContent>
              </Select>
            </Field>
            {isAgent && <label className="flex items-center justify-between border-t border-white/5 pt-3">Available for new case assignments<Switch checked={avail} onCheckedChange={toggleAvail} data-testid="agent-availability-switch" /></label>}
            <p className="text-[11px] text-slate-500">Theme changes apply instantly. Click "Save profile" to store notification preferences.</p>
          </div>
        </GlassCard>
        <GlassCard title="Password & security" icon={KeyRound} testId="security-card">
          <p className="mb-3 text-sm text-slate-400">Change your password, manage sessions and connected Google account.</p>
          <Button variant="outline" onClick={() => openUserProfile()} data-testid="manage-security-btn">Manage password & sessions</Button>
        </GlassCard>
      </div>
    </div>
  );
}

function RiskConfig() {
  const api = useApi();
  const { isL2 } = useMe();
  const q = useQuery({ queryKey: ["risk-config"], queryFn: async () => (await api.get("/settings/risk")).data });
  const [cfg, setCfg] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (q.data) setCfg(JSON.parse(JSON.stringify(q.data.config))); }, [q.data]);
  if (!cfg) return <LoadingBlock rows={4} />;
  const sum = Object.values(cfg.weights).reduce((s, v) => s + Number(v || 0), 0);
  const num = (sec, k) => (e) => setCfg({ ...cfg, [sec]: { ...cfg[sec], [k]: Number(e.target.value) } });
  const save = async () => {
    setBusy(true);
    try { await api.put("/settings/risk", cfg); await api.post("/settings/risk/rescore"); toast.success("Saved – all open cases are being re-scored"); q.refetch(); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <GlassCard title="AI risk engine (model riq-det-2.0)" icon={SlidersHorizontal} testId="risk-config-card">
      <div className="mb-4 space-y-1.5 text-xs text-slate-400" data-testid="risk-model-explainer">
        <p>Score = Σ weight × factor, each factor 0–1. Every factor shows its own reason on the case page, and each score has a confidence level based on how much evidence exists.</p>
        <ul className="list-disc space-y-0.5 pl-4">
          <li><b className="text-slate-300">Days past due</b>: follows RBI buckets (SMA-0 to NPA); reaches 1 at the &ldquo;Dpd full&rdquo; day count.</li>
          <li><b className="text-slate-300">Recent missed EMIs</b>: last &ldquo;Recent window&rdquo; EMIs, the latest counting most (&ldquo;Recency decay&rdquo; 0–1, lower = focus on latest). <b className="text-slate-300">Payment track record</b>: overall miss share, or Good/Average/Poor.</li>
          <li><b className="text-slate-300">Promise reliability</b>: broken vs kept promises, smoothed so one promise isn&apos;t over-read; overdue open promises add risk.</li>
          <li><b className="text-slate-300">Reachability</b>: recent calls that didn&apos;t reach the customer (wrong number counts double). <b className="text-slate-300">Willingness</b>: refusals vs promises on reached calls, plus note sentiment.</li>
          <li><b className="text-slate-300">Repayment progress</b>: share of original dues still unpaid (neutral for cases under 15 days old). <b className="text-slate-300">Amount at stake</b>: outstanding on a log scale up to &ldquo;Amount cap&rdquo;.</li>
          <li>Fully recovered cases score 0. The LLM only supplies sentiment and text; it never sets the score.</li>
        </ul>
      </div>
      <fieldset disabled={!isL2} className="space-y-4">
        <div><p className="label-xs mb-2">Weights (sum {sum}{sum !== 100 && " – must be 100"})</p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{Object.keys(cfg.weights).map((k) => <Field key={k} label={RISK_LABELS[k] || label(k)}><Input type="number" value={cfg.weights[k]} onChange={num("weights", k)} className="h-9 border-slate-700 bg-[#0b1024]" data-testid={`weight-${k}`} /></Field>)}</div></div>
        <div><p className="label-xs mb-2">Calibration</p>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{Object.keys(cfg.normalisation).map((k) => <Field key={k} label={RISK_LABELS[k] || label(k)}><Input type="number" value={cfg.normalisation[k]} onChange={num("normalisation", k)} className="h-9 border-slate-700 bg-[#0b1024]" data-testid={`norm-${k}`} /></Field>)}</div></div>
        <div><p className="label-xs mb-2">Risk thresholds</p>
          <div className="grid grid-cols-2 gap-3"><Field label="Low risk up to"><Input type="number" value={cfg.thresholds.low_max} onChange={num("thresholds", "low_max")} className="h-9 border-slate-700 bg-[#0b1024]" data-testid="threshold-low" /></Field>
            <Field label="Medium risk up to (above = High)"><Input type="number" value={cfg.thresholds.medium_max} onChange={num("thresholds", "medium_max")} className="h-9 border-slate-700 bg-[#0b1024]" data-testid="threshold-medium" /></Field></div></div>
        <div><p className="label-xs mb-2">LLM (sentiment & recommendations)</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="flex items-center gap-2 text-sm"><Switch checked={cfg.llm.enabled} onCheckedChange={(v) => setCfg({ ...cfg, llm: { ...cfg.llm, enabled: v } })} data-testid="llm-enabled-switch" />LLM enabled (else fallback)</label>
            <Field label="Provider"><Input value={cfg.llm.provider} onChange={(e) => setCfg({ ...cfg, llm: { ...cfg.llm, provider: e.target.value } })} className="h-9 border-slate-700 bg-[#0b1024]" data-testid="llm-provider-input" /></Field>
            <Field label="Model"><Input value={cfg.llm.model} onChange={(e) => setCfg({ ...cfg, llm: { ...cfg.llm, model: e.target.value } })} className="h-9 border-slate-700 bg-[#0b1024]" data-testid="llm-model-input" /></Field>
          </div>
          <Field label="Prompt template"><Textarea rows={4} value={cfg.llm.prompt_template} onChange={(e) => setCfg({ ...cfg, llm: { ...cfg.llm, prompt_template: e.target.value } })} className="mt-2 border-slate-700 bg-[#0b1024] font-mono text-xs" data-testid="llm-prompt-input" /></Field>
        </div>
      </fieldset>
      {isL2 ? <div className="mt-4 flex gap-2"><Button onClick={save} disabled={busy || sum !== 100} className="bg-violet-600 hover:bg-violet-500" data-testid="risk-config-save-btn">{busy && <Spinner className="mr-2" />}Save & re-score</Button>
        <Button variant="ghost" onClick={() => setCfg(JSON.parse(JSON.stringify(q.data.defaults)))} data-testid="risk-config-defaults-btn">Load defaults</Button></div>
        : <p className="mt-3 text-xs text-slate-500">Read-only – only Level 2 managers can change the scoring model.</p>}
    </GlassCard>
  );
}

function UsersAdmin() {
  const api = useApi();
  const qc = useQueryClient();
  const { me } = useMe();
  const q = useQuery({ queryKey: ["users"], queryFn: async () => (await api.get("/users")).data });
  const change = async (uid, role) => {
    try { await api.patch(`/users/${uid}/role`, { role }); toast.success("Role updated"); qc.invalidateQueries({ queryKey: ["users"] }); qc.invalidateQueries({ queryKey: ["agents"] }); }
    catch (e) { toast.error(apiError(e)); }
  };
  const restore = async (uid) => {
    try { await api.post(`/users/${uid}/restore`); toast.success("Back on the waiting list"); qc.invalidateQueries({ queryKey: ["users"] }); qc.invalidateQueries({ queryKey: ["signups"] }); }
    catch (e) { toast.error(apiError(e)); }
  };
  if (q.isLoading) return <LoadingBlock rows={4} />;
  return (
    <GlassCard title="Users & roles" icon={Users} testId="users-admin-card">
      <p className="mb-3 text-xs text-slate-400">New sign-ups start as "Pending approval" with no access. Giving someone the Agent role creates their agent profile.</p>
      <ul className="divide-y divide-white/5">
        {q.data.users.map((u) => (
          <li key={u.user_id} className="flex flex-wrap items-center gap-3 py-2.5 text-sm" data-testid={`user-row-${u.email}`}>
            <div className="min-w-0 flex-1"><div className="font-medium text-slate-100">{u.name}{u.user_id === me.user_id && " (you)"}{u.rejected && <span className="ml-2 rounded-full bg-red-500/15 px-2 py-0.5 text-[10px] font-semibold text-red-300" data-testid={`user-declined-${u.email}`}>Declined</span>}</div><div className="text-xs text-slate-500">{u.email} · joined {fmtDate(u.created_at)}</div></div>
            {u.rejected && <Button size="sm" variant="outline" className="border-slate-700" onClick={() => restore(u.user_id)} data-testid={`user-restore-${u.email}`}>Restore to waiting list</Button>}
            <Select value={u.role} onValueChange={(v) => change(u.user_id, v)}>
              <SelectTrigger className="h-9 w-48 border-slate-700 bg-[#0b1024]" data-testid={`user-role-select-${u.email}`}><SelectValue /></SelectTrigger>
              <SelectContent>{q.data.roles.map((r) => <SelectItem key={r.value} value={r.value}>{r.label}</SelectItem>)}</SelectContent>
            </Select>
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}

function DemoData() {
  const api = useApi();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const purge = async () => { try { const r = (await api.delete("/demo-data")).data; toast.success(`Removed ${r.removed_cases} sample cases`); qc.invalidateQueries(); } catch (e) { toast.error(apiError(e)); } setOpen(false); };
  return (
    <GlassCard title="Sample data" icon={Database} testId="demo-data-card">
      <p className="mb-3 text-sm text-slate-400">The app ships with clearly marked sample cases (badge "Sample", payments labelled "sample data"). Remove them before using real customer records.</p>
      <Button variant="outline" className="border-red-500/40 text-red-300 hover:bg-red-500/10" onClick={() => setOpen(true)} data-testid="purge-demo-btn">Remove all sample data</Button>
      <ConfirmDialog open={open} onOpenChange={setOpen} destructive title="Remove all sample data?" description="Deletes every record flagged as sample (cases, loans, customers, their activities and demo payments). Real records are untouched." confirmText="Remove" onConfirm={purge} />
    </GlassCard>
  );
}

export default function SettingsPage({ profileOnly }) {
  const { isManager, isL2 } = useMe();
  return (
    <div className="space-y-5">
      <PageHeader title={profileOnly ? "Profile" : "Settings"} subtitle={profileOnly ? "Your account details" : "Account, notifications and platform configuration"} />
      <Profile />
      <MySessions />
      {!profileOnly && isManager && <SessionsAdmin />}
      {!profileOnly && <RiskConfig />}
      {!profileOnly && isL2 && <UsersAdmin />}
      {!profileOnly && isL2 && <DemoData />}
      {!profileOnly && isManager && !isL2 && <p className="text-xs text-slate-500">User roles and sample-data removal are available to Level 2 managers.</p>}
    </div>
  );
}
