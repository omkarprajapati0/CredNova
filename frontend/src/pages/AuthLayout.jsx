import { useState } from "react";
import { Show } from "@clerk/react";
import { Navigate, useLocation } from "react-router-dom";
import { BarChart3, ShieldCheck, BrainCircuit, MapPinned, Briefcase, Navigation } from "lucide-react";

const PORTALS = [["manager", "Manager", Briefcase], ["agent", "Field Agent", Navigation]];

function SignedOutNotice() {
  const [show] = useState(() => { const v = sessionStorage.getItem("cn-signed-out"); sessionStorage.removeItem("cn-signed-out"); return !!v; });
  if (!show) return null;
  return <p className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200" data-testid="signed-out-notice">Your session was signed out by a manager or from another device. Please sign in again.</p>;
}

function PortalTabs({ signUp }) {
  const [portal, setPortal] = useState(sessionStorage.getItem("cn-portal") || "manager");
  const pick = (p) => { setPortal(p); sessionStorage.setItem("cn-portal", p); };
  if (!sessionStorage.getItem("cn-portal")) sessionStorage.setItem("cn-portal", portal);
  return (
    <div className="w-full max-w-[400px]">
      <p className="mb-2 text-center text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">{signUp ? "Sign up as" : "Sign in as"}</p>
      <div className="grid grid-cols-2 gap-2 rounded-2xl border border-slate-700 bg-[#0b1024] p-1.5" role="tablist" data-testid="portal-tabs">
        {PORTALS.map(([v, l, Icon]) => (
          <button key={v} role="tab" aria-selected={portal === v} onClick={() => pick(v)} data-testid={`portal-tab-${v}`}
            className={`flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${portal === v ? "nav-active text-white" : "text-slate-400 hover:text-white"}`}>
            <Icon className="h-4 w-4" />{l}
          </button>
        ))}
      </div>
      <p className="mt-2 text-center text-[11px] text-slate-500">
        {portal === "manager" ? "Dashboards, case uploads, allocation, analytics and audit." : "Your assigned cases, calls, visits with GPS and payments."}
      </p>
    </div>
  );
}

const POINTS = [
  [BrainCircuit, "Explainable AI risk scoring", "Transparent weighted model with LLM sentiment insights"],
  [MapPinned, "Field-ready agent workspace", "Opt-in GPS check-ins, visits and promises on mobile"],
  [ShieldCheck, "Every action audited", "Role-based access and a complete case trail"],
];

export default function AuthLayout({ children }) {
  const { pathname } = useLocation();
  return (
    <div className="flex min-h-screen">
      <Show when="signed-in"><Navigate to="/" replace /></Show>
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden border-r border-white/5 p-12 lg:flex">
        <div className="pointer-events-none absolute -left-40 top-20 h-[480px] w-[480px] rounded-full bg-violet-600/25 blur-[120px]" />
        <div className="pointer-events-none absolute bottom-0 right-0 h-[380px] w-[380px] rounded-full bg-blue-600/20 blur-[120px]" />
        <div className="relative flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br from-violet-500 to-blue-500 shadow-[0_0_30px_rgba(139,92,246,.6)]"><BarChart3 className="h-6 w-6 text-white" /></div>
          <span className="text-2xl font-extrabold text-white">Cred<span className="text-violet-400">Nova</span></span>
        </div>
        <div className="relative space-y-8">
          <h1 className="text-4xl font-bold leading-tight text-white xl:text-5xl">One Case.<br />One Trail.<br /><span className="bg-gradient-to-r from-violet-400 to-sky-400 bg-clip-text text-transparent">Full Visibility.</span></h1>
          <ul className="space-y-5">
            {POINTS.map(([Icon, t, d]) => (
              <li key={t} className="flex gap-4">
                <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-violet-500/30 bg-violet-500/10"><Icon className="h-5 w-5 text-violet-300" /></div>
                <div><div className="font-semibold text-slate-100">{t}</div><div className="text-sm text-slate-400">{d}</div></div>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-slate-500">AI-powered debt recovery & collection management · Respectful, compliant recovery</p>
      </div>
      <div className="flex flex-1 flex-col items-center justify-center gap-6 px-4 py-10">
        <div className="text-center lg:hidden">
          <div className="text-2xl font-extrabold text-white">Cred<span className="text-violet-400">Nova</span></div>
          <div className="text-xs text-slate-400">One Case. One Trail. Full Visibility.</div>
        </div>
        {pathname.startsWith("/sign-in") && <SignedOutNotice />}
        {(pathname.startsWith("/sign-in") || pathname.startsWith("/sign-up")) && <PortalTabs signUp={pathname.startsWith("/sign-up")} />}
        <div data-testid="auth-form-container">{children}</div>
      </div>
    </div>
  );
}
