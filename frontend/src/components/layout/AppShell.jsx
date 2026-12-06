import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useClerk } from "@clerk/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  LayoutDashboard, UploadCloud, FolderKanban, Shuffle, Users, BarChart3, FileText, ShieldCheck, Settings, LogOut,
  PhoneCall, MapPin, Wallet, UserCircle, ChevronsLeft, ChevronsRight, Menu, Search, X, Navigation, WifiOff, CloudUpload, Sun, Moon,
} from "lucide-react";
import { useTheme } from "@/lib/theme";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { useMe, useGps } from "@/context/AppContext";
import { useApi } from "@/lib/api";
import { useOfflineQueue } from "@/lib/offlineQueue";
import { label } from "@/lib/format";
import NotificationBell from "@/components/layout/NotificationBell";
import { RiskBadge } from "@/components/common";

const MANAGER_NAV = [
  ["Dashboard", "/manager", LayoutDashboard], ["Upload Cases", "/upload", UploadCloud], ["Case Management", "/cases", FolderKanban],
  ["Case Allocation", "/allocation", Shuffle], ["Agents", "/agents", Users], ["Analytics", "/analytics", BarChart3],
  ["Reports", "/reports", FileText], ["Audit Logs", "/audit", ShieldCheck], ["Settings", "/settings", Settings],
];
const AGENT_NAV = [
  ["Dashboard", "/agent", LayoutDashboard], ["My Cases", "/cases", FolderKanban], ["Call History", "/history/calls", PhoneCall],
  ["Visit Logs", "/history/visits", MapPin], ["Payment History", "/history/payments", Wallet], ["Profile", "/profile", UserCircle],
  ["Settings", "/settings", Settings],
];

const Logo = ({ compact }) => (
  <Link to="/" className="flex items-center gap-2.5 px-2" data-testid="brand-logo">
    <div className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-violet-500 to-blue-500 shadow-[0_0_20px_rgba(139,92,246,.5)]">
      <BarChart3 className="h-5 w-5 text-white" />
    </div>
    {!compact && (
      <div>
        <div className="text-lg font-extrabold leading-none tracking-tight text-white">Cred<span className="text-violet-400">Nova</span></div>
        <div className="mt-1 text-[10px] leading-none text-slate-400">One Case. One Trail. Full Visibility.</div>
      </div>
    )}
  </Link>
);

function useSignOut() {
  const { signOut } = useClerk();
  const api = useApi();
  const qc = useQueryClient();
  return async () => {
    try { await api.post("/auth/event", { event: "logout" }); } catch {}
    sessionStorage.removeItem("riq-login-logged");
    qc.clear();
    await signOut({ redirectUrl: "/sign-in" });
  };
}

function SideNav({ collapsed, onNavigate }) {
  const { me, isManager } = useMe();
  const gps = useGps();
  const doSignOut = useSignOut();
  const nav = isManager ? MANAGER_NAV : AGENT_NAV;
  return (
    <div className="flex h-full flex-col gap-6 py-5">
      <Logo compact={collapsed} />
      <nav className="flex-1 space-y-1 px-3" aria-label="Main">
        {nav.map(([name, to, Icon]) => (
          <NavLink key={to} to={to} onClick={onNavigate} title={name} data-testid={`nav-${name.toLowerCase().replace(/ /g, "-")}`}
            className={({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors duration-150 ${
              isActive ? "nav-active text-white" : "text-slate-400 hover:bg-white/5 hover:text-slate-100"} ${collapsed ? "justify-center" : ""}`}>
            <Icon className="h-[18px] w-[18px] shrink-0" />
            {!collapsed && <span>{name}</span>}
          </NavLink>
        ))}
      </nav>
      <div className="space-y-2 px-3">
        {!collapsed && (
          <div className="glass p-3 text-xs" data-testid="sidebar-status-card">
            <div className="flex items-center gap-2 font-semibold text-emerald-300"><span className="pulse-dot h-2 w-2 rounded-full bg-emerald-400" />Online</div>
            {me?.role === "agent" && (
              <div className="mt-1 flex items-center gap-1.5 text-slate-400"><Navigation className="h-3 w-3" />{gps.active ? "On duty · sharing location" : "Off duty · location off"}</div>
            )}
            <div className="mt-1 text-slate-400">{me?.role_label}</div>
          </div>
        )}
        <button onClick={doSignOut} data-testid="nav-logout" title="Logout"
          className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-400 transition-colors hover:bg-red-500/10 hover:text-red-300 ${collapsed ? "justify-center" : ""}`}>
          <LogOut className="h-[18px] w-[18px]" />{!collapsed && "Logout"}
        </button>
      </div>
    </div>
  );
}

function GlobalSearch() {
  const api = useApi();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const { data = [] } = useQuery({ queryKey: ["search", q], enabled: q.length >= 2, queryFn: async () => (await api.get("/search", { params: { q } })).data });
  return (
    <div className="relative hidden md:block">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search case, customer, loan…" data-testid="global-search-input"
        className="h-9 w-64 rounded-full border-slate-700/60 bg-[#0b1024] pl-9 text-sm lg:w-80" />
      {q.length >= 2 && (
        <div className="glass absolute left-0 right-0 top-11 z-50 p-1" data-testid="global-search-results">
          {data.length === 0 && <div className="p-3 text-xs text-slate-400">No matching cases</div>}
          {data.map((c) => (
            <button key={c.id} onClick={() => { setQ(""); nav(`/cases/${c.id}`); }} data-testid={`search-result-${c.case_number}`}
              className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm hover:bg-white/5">
              <span><span className="font-semibold text-white">{c.case_number}</span> <span className="text-slate-400">· {c.customer_name} · {c.loan_number}</span></span>
              <RiskBadge risk={c.risk_category} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Crumbs() {
  const { pathname } = useLocation();
  const parts = pathname.split("/").filter(Boolean);
  return (
    <nav className="hidden items-center gap-1.5 text-xs text-slate-500 sm:flex" aria-label="Breadcrumb" data-testid="breadcrumbs">
      <Link to="/" className="hover:text-slate-300">Home</Link>
      {parts.map((p, i) => (
        <span key={i} className="flex items-center gap-1.5">/<span className={i === parts.length - 1 ? "text-slate-300" : ""}>{p.length > 20 ? "Details" : label(p)}</span></span>
      ))}
    </nav>
  );
}

function TopBar({ onMenu }) {
  const { me, isAgent } = useMe();
  const gps = useGps();
  const nav = useNavigate();
  const doSignOut = useSignOut();
  const { online, pending } = useOfflineQueue();
  const [theme, setTheme] = useTheme();
  return (
    <header className="no-print sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-white/5 bg-[#070b19]/80 px-4 backdrop-blur-xl sm:px-6">
      <button className="rounded-lg p-2 text-slate-300 hover:bg-white/5 lg:hidden" onClick={onMenu} aria-label="Open menu" data-testid="mobile-menu-btn"><Menu className="h-5 w-5" /></button>
      <div className="flex min-w-0 flex-1 items-center gap-4"><Crumbs /><GlobalSearch /></div>
      {!online && <span className="flex items-center gap-1 rounded-full bg-red-500/15 px-2.5 py-1 text-xs text-red-300" data-testid="offline-indicator"><WifiOff className="h-3.5 w-3.5" />Offline</span>}
      {pending > 0 && <span className="flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-1 text-xs text-amber-300" data-testid="queue-indicator"><CloudUpload className="h-3.5 w-3.5" />{pending} queued</span>}
      {isAgent && (
        <button onClick={() => (gps.active ? gps.stop() : gps.start())} data-testid="gps-toggle-btn" title={gps.active ? "Managers see your live location for nearby case allocation. Tap to go off duty." : "Go on duty to share your live location for nearby case allocation"}
          className={`hidden items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors sm:flex ${gps.active ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300" : "border-slate-600 text-slate-300 hover:border-sky-500/50"}`}>
          <Navigation className="h-3.5 w-3.5" />{gps.active ? "On duty · tap to stop" : "Go on duty"}
        </button>
      )}
      <button onClick={() => setTheme(theme === "light" ? "dark" : "light")} className="rounded-full p-2 text-slate-300 hover:bg-white/5"
        aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"} title={theme === "light" ? "Dark mode" : "Light mode"} data-testid="theme-toggle-btn">
        {theme === "light" ? <Moon className="h-5 w-5" /> : <Sun className="h-5 w-5" />}
      </button>
      <NotificationBell />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button className="flex items-center gap-2 rounded-full p-1 pr-3 hover:bg-white/5" data-testid="profile-menu-trigger">
            <div className="grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-violet-500 to-sky-500 text-xs font-bold text-white">
              {(me?.name || "?").split(" ").map((x) => x[0]).slice(0, 2).join("")}
            </div>
            <div className="hidden text-left leading-tight sm:block"><div className="text-sm font-semibold text-white">{me?.name}</div><div className="text-[11px] text-slate-400">{me?.role_label}</div></div>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56 border-slate-700 bg-[#0d1329]">
          <DropdownMenuLabel className="text-xs text-slate-400">{me?.email}</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => nav("/profile")} data-testid="menu-profile">Profile</DropdownMenuItem>
          <DropdownMenuItem onClick={() => nav("/settings")} data-testid="menu-settings">Settings</DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={doSignOut} className="text-red-300" data-testid="menu-logout">Sign out</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}

export default function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("riq-collapsed") === "1");
  const [mobile, setMobile] = useState(false);
  const { pathname } = useLocation();
  const api = useApi();
  useEffect(() => { localStorage.setItem("riq-collapsed", collapsed ? "1" : "0"); }, [collapsed]);
  useEffect(() => {
    if (!sessionStorage.getItem("riq-login-logged")) {
      sessionStorage.setItem("riq-login-logged", "1");
      api.post("/auth/event", { event: "login" }).catch(() => {});
    }
  }, [api]);
  return (
    <div className="flex min-h-screen">
      <aside className={`no-print sticky top-0 hidden h-screen shrink-0 border-r border-white/5 bg-[#0a0f24]/90 transition-[width] duration-200 lg:block ${collapsed ? "w-[76px]" : "w-[250px]"}`}>
        <SideNav collapsed={collapsed} />
        <button onClick={() => setCollapsed((c) => !c)} data-testid="sidebar-collapse-btn" aria-label="Toggle sidebar"
          className="absolute -right-3 top-20 grid h-6 w-6 place-items-center rounded-full border border-slate-700 bg-[#131b38] text-slate-300 hover:text-white">
          {collapsed ? <ChevronsRight className="h-3.5 w-3.5" /> : <ChevronsLeft className="h-3.5 w-3.5" />}
        </button>
      </aside>
      <Sheet open={mobile} onOpenChange={setMobile}>
        <SheetContent side="left" className="w-[270px] border-slate-800 bg-[#0a0f24] p-0">
          <button className="absolute right-3 top-3 text-slate-400" onClick={() => setMobile(false)} aria-label="Close menu"><X className="h-4 w-4" /></button>
          <SideNav onNavigate={() => setMobile(false)} />
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setMobile(true)} />
        <main key={pathname} className="fade-up mx-auto w-full max-w-[1480px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
