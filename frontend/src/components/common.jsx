import { Link } from "react-router-dom";
import { AlertTriangle, Inbox, Loader2, ChevronLeft, ChevronRight } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { label } from "@/lib/format";

export const GlassCard = ({ title, icon: Icon, action, children, className = "", testId }) => (
  <section data-testid={testId} className={`glass p-5 fade-up ${className}`}>
    {(title || action) && (
      <header className="mb-4 flex items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-100">
          {Icon && <Icon className="h-4 w-4 text-violet-400" />}
          {title}
        </h2>
        {action}
      </header>
    )}
    {children}
  </section>
);

const TILE = {
  violet: { bg: "from-violet-600/90 to-indigo-700/80", glow: "shadow-[0_0_30px_rgba(139,92,246,.35)]", stroke: "#e9d5ff" },
  green: { bg: "from-emerald-600/90 to-teal-700/80", glow: "shadow-[0_0_30px_rgba(16,185,129,.3)]", stroke: "#bbf7d0" },
  blue: { bg: "from-blue-600/90 to-sky-700/80", glow: "shadow-[0_0_30px_rgba(59,130,246,.3)]", stroke: "#bfdbfe" },
  amber: { bg: "from-amber-500/90 to-orange-600/80", glow: "shadow-[0_0_30px_rgba(245,158,11,.3)]", stroke: "#fde68a" },
};

export const KpiTile = ({ color = "violet", icon: Icon, value, caption, delta, spark = [], testId }) => {
  const t = TILE[color];
  const showSpark = spark.length > 1;
  const flat = showSpark && spark.every((v) => v === spark[0]);
  return (
    <div data-testid={testId} className={`kpi-tile fade-up bg-gradient-to-br ${t.bg} ${t.glow} border border-white/15 p-4 ${showSpark ? "pb-10" : ""}`}>
      <div className="relative z-10 flex items-start gap-3">
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-white/20 backdrop-blur">
          <Icon className="h-5 w-5 text-white" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="tnum truncate text-2xl font-bold text-white sm:text-[26px]">{value}</div>
          <div className="text-xs font-medium text-white/80">{caption}</div>
        </div>
        {delta !== undefined && delta !== null && (
          <span className="tnum rounded-full bg-black/20 px-2 py-0.5 text-[11px] font-semibold text-white">
            {delta >= 0 ? "↑" : "↓"} {Math.abs(delta)}%
          </span>
        )}
      </div>
      {showSpark && (
        <div className="pointer-events-none absolute bottom-1 right-0 h-8 w-2/3 opacity-60" data-testid="kpi-sparkline">
          <ResponsiveContainer>
            <AreaChart data={spark.map((v, i) => ({ i, v }))}>
              <YAxis hide domain={["dataMin", "dataMax"]} />
              <Area type="monotone" dataKey="v" baseValue="dataMin" stroke={t.stroke} fill={t.stroke} fillOpacity={flat ? 0 : 0.15} strokeWidth={2} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};

const RISK = {
  high: "bg-red-500/15 text-red-300 border-red-500/40 shadow-[0_0_10px_rgba(239,68,68,.25)]",
  medium: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  low: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
};
export const RiskBadge = ({ risk, score }) => (
  <span data-testid="risk-badge" className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${RISK[risk] || "border-slate-600 text-slate-400"}`}>
    {risk || "unscored"}{score !== undefined && score !== null ? <span className="tnum opacity-80">· {score}</span> : null}
  </span>
);

const STATUS = {
  new: "text-slate-300 border-slate-500/40 bg-slate-500/10", assigned: "text-sky-300 border-sky-500/40 bg-sky-500/10",
  contacted: "text-blue-300 border-blue-500/40 bg-blue-500/10", follow_up: "text-violet-300 border-violet-500/40 bg-violet-500/10",
  promise_to_pay: "text-amber-300 border-amber-500/40 bg-amber-500/10", partially_paid: "text-teal-300 border-teal-500/40 bg-teal-500/10",
  escalated: "text-red-300 border-red-500/40 bg-red-500/10", recovered: "text-emerald-300 border-emerald-500/40 bg-emerald-500/10",
  closed: "text-slate-400 border-slate-600 bg-slate-700/20", pending: "text-amber-300 border-amber-500/40 bg-amber-500/10",
  successful: "text-emerald-300 border-emerald-500/40 bg-emerald-500/10", failed: "text-red-300 border-red-500/40 bg-red-500/10",
  refunded: "text-slate-300 border-slate-500/40 bg-slate-500/10", fulfilled: "text-emerald-300 border-emerald-500/40 bg-emerald-500/10",
  broken: "text-red-300 border-red-500/40 bg-red-500/10", cancelled: "text-slate-400 border-slate-600 bg-slate-700/20",
  scheduled: "text-sky-300 border-sky-500/40 bg-sky-500/10", in_progress: "text-violet-300 border-violet-500/40 bg-violet-500/10",
  completed: "text-emerald-300 border-emerald-500/40 bg-emerald-500/10",
};
export const StatusBadge = ({ status }) => (
  <span data-testid="status-badge" className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${STATUS[status] || STATUS.new}`}>
    {label(status)}
  </span>
);

export const SampleBadge = ({ show }) =>
  show ? <span className="rounded border border-amber-400/40 bg-amber-400/10 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-amber-300">Sample</span> : null;

export const EmptyState = ({ title = "Nothing here yet", hint, action, icon: Icon = Inbox }) => (
  <div data-testid="empty-state" className="flex flex-col items-center justify-center gap-2 py-10 text-center">
    <div className="grid h-12 w-12 place-items-center rounded-full bg-violet-500/10"><Icon className="h-5 w-5 text-violet-300" /></div>
    <p className="text-sm font-semibold text-slate-200">{title}</p>
    {hint && <p className="max-w-sm text-xs text-slate-400">{hint}</p>}
    {action}
  </div>
);

export const ErrorState = ({ message, onRetry }) => (
  <div data-testid="error-state" className="flex items-center gap-3 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-200">
    <AlertTriangle className="h-4 w-4 shrink-0" />
    <span className="flex-1">{message || "Something went wrong."}</span>
    {onRetry && <Button size="sm" variant="outline" onClick={onRetry} data-testid="error-retry-btn">Retry</Button>}
  </div>
);

export const LoadingBlock = ({ rows = 4, h = "h-10" }) => (
  <div className="space-y-2" data-testid="loading-skeleton">
    {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className={`${h} w-full bg-slate-800/60`} />)}
  </div>
);

export const Spinner = ({ className = "" }) => <Loader2 className={`h-4 w-4 animate-spin ${className}`} />;

export const ConfirmDialog = ({ open, onOpenChange, title, description, confirmText = "Confirm", onConfirm, destructive }) => (
  <AlertDialog open={open} onOpenChange={onOpenChange}>
    <AlertDialogContent className="border-slate-700 bg-[#0d1329]" data-testid="confirm-dialog">
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        {description && <AlertDialogDescription>{description}</AlertDialogDescription>}
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel data-testid="confirm-cancel-btn">Cancel</AlertDialogCancel>
        <AlertDialogAction data-testid="confirm-ok-btn" onClick={onConfirm} className={destructive ? "bg-red-600 hover:bg-red-700" : ""}>
          {confirmText}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
);

export const PageHeader = ({ title, subtitle, actions }) => (
  <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
    <div>
      <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl" data-testid="page-title">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-slate-400">{subtitle}</p>}
    </div>
    {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
  </div>
);

export const Pager = ({ page, pageSize, total, onPage }) => {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="mt-4 flex items-center justify-between text-xs text-slate-400" data-testid="pager">
      <span className="tnum">{total ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total}` : "0 results"}</span>
      <div className="flex items-center gap-1">
        <Button size="icon" variant="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)} data-testid="pager-prev" aria-label="Previous page"><ChevronLeft className="h-4 w-4" /></Button>
        <span className="tnum px-2">{page} / {pages}</span>
        <Button size="icon" variant="ghost" disabled={page >= pages} onClick={() => onPage(page + 1)} data-testid="pager-next" aria-label="Next page"><ChevronRight className="h-4 w-4" /></Button>
      </div>
    </div>
  );
};

export const ViewAll = ({ to, testId }) => (
  <Link to={to} data-testid={testId} className="text-xs font-semibold text-sky-400 transition-colors hover:text-sky-300">View all →</Link>
);

export const Field = ({ label: l, error, children, hint }) => (
  <label className="block space-y-1.5">
    <span className="text-xs font-medium text-slate-300">{l}</span>
    {children}
    {hint && !error && <span className="block text-[11px] text-slate-500">{hint}</span>}
    {error && <span className="block text-[11px] text-red-400" data-testid="field-error">{error}</span>}
  </label>
);
