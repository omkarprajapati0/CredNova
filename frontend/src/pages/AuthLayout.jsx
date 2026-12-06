import { Show } from "@clerk/react";
import { Navigate } from "react-router-dom";
import { BarChart3, ShieldCheck, BrainCircuit, MapPinned } from "lucide-react";

const POINTS = [
  [BrainCircuit, "Explainable AI risk scoring", "Transparent weighted model with LLM sentiment insights"],
  [MapPinned, "Field-ready agent workspace", "Opt-in GPS check-ins, visits and promises on mobile"],
  [ShieldCheck, "Every action audited", "Role-based access and a complete case trail"],
];

export default function AuthLayout({ children }) {
  return (
    <div className="flex min-h-screen">
      <Show when="signed-in"><Navigate to="/" replace /></Show>
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden border-r border-white/5 p-12 lg:flex">
        <div className="pointer-events-none absolute -left-40 top-20 h-[480px] w-[480px] rounded-full bg-violet-600/25 blur-[120px]" />
        <div className="pointer-events-none absolute bottom-0 right-0 h-[380px] w-[380px] rounded-full bg-blue-600/20 blur-[120px]" />
        <div className="relative flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br from-violet-500 to-blue-500 shadow-[0_0_30px_rgba(139,92,246,.6)]"><BarChart3 className="h-6 w-6 text-white" /></div>
          <span className="text-2xl font-extrabold text-white">Recover<span className="text-violet-400">IQ</span></span>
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
          <div className="text-2xl font-extrabold text-white">Recover<span className="text-violet-400">IQ</span></div>
          <div className="text-xs text-slate-400">One Case. One Trail. Full Visibility.</div>
        </div>
        <div data-testid="auth-form-container">{children}</div>
      </div>
    </div>
  );
}
