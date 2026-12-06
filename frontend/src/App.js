import "@/App.css";
import { useState } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { Show, SignIn, SignUp, useClerk } from "@clerk/react";
import { Button } from "@/components/ui/button";
import { Toaster } from "@/components/ui/sonner";
import { useTheme } from "@/lib/theme";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import { MeProvider, GpsProvider, useMe } from "@/context/AppContext";
import AppShell from "@/components/layout/AppShell";
import { ErrorState, LoadingBlock } from "@/components/common";
import AuthLayout from "@/pages/AuthLayout";
import PendingPage from "@/pages/PendingPage";
import ManagerDashboard from "@/pages/ManagerDashboard";
import AgentDashboard from "@/pages/AgentDashboard";
import UploadCases from "@/pages/UploadCases";
import CaseManagement from "@/pages/CaseManagement";
import CaseDetail from "@/pages/CaseDetail";
import Allocation from "@/pages/Allocation";
import Agents from "@/pages/Agents";
import Analytics from "@/pages/Analytics";
import Reports from "@/pages/Reports";
import AuditLogs from "@/pages/AuditLogs";
import SettingsPage from "@/pages/Settings";
import History from "@/pages/History";
import PublicPay from "@/pages/PublicPay";

function Gate({ allow, children }) {
  const { me, loading, error, refetch } = useMe();
  if (loading) return <div className="p-8"><LoadingBlock rows={6} h="h-16" /></div>;
  if (error) return <div className="p-8"><ErrorState message="Could not load your profile." onRetry={refetch} /></div>;
  if (me.role === "pending") return <PendingPage />;
  if (allow && !allow.includes(me.role)) return <Navigate to="/" replace />;
  return children;
}

function PortalMismatch({ chosen, onContinue }) {
  const { me, isManager } = useMe();
  const { signOut } = useClerk();
  const actual = isManager ? "Manager" : "Field Agent";
  return (
    <div className="grid min-h-screen place-items-center p-6">
      <div className="glass max-w-md p-8 text-center" data-testid="portal-mismatch-card">
        <h1 className="text-xl font-bold text-white">This is a {actual} account</h1>
        <p className="mt-2 text-sm text-slate-400">
          You chose the <b className="text-slate-200">{chosen === "agent" ? "Field Agent" : "Manager"}</b> portal, but <b className="text-slate-200">{me.email}</b> has the role <b className="text-slate-200">{me.role_label}</b>. Roles are set by a Level 2 manager.
        </p>
        <div className="mt-6 flex justify-center gap-2">
          <Button onClick={onContinue} className="bg-violet-600 hover:bg-violet-500" data-testid="portal-continue-btn">Continue as {actual}</Button>
          <Button variant="ghost" onClick={() => { sessionStorage.removeItem("cn-portal"); signOut({ redirectUrl: "/sign-in" }); }} data-testid="portal-signout-btn">Use another account</Button>
        </div>
      </div>
    </div>
  );
}

function Home() {
  const { me, loading, isManager } = useMe();
  const [portal, setPortal] = useState(() => sessionStorage.getItem("cn-portal"));
  if (loading || !me) return <div className="p-8"><LoadingBlock rows={6} h="h-16" /></div>;
  if (me.role === "pending") return <PendingPage />;
  const target = isManager ? "/manager" : "/agent";
  if (portal && (portal === "manager") !== !!isManager) {
    return <PortalMismatch chosen={portal} onContinue={() => { sessionStorage.removeItem("cn-portal"); setPortal(null); }} />;
  }
  if (portal) sessionStorage.removeItem("cn-portal");
  return <Navigate to={target} replace />;
}

const M = ["manager_l1", "manager_l2"];
const STAFF = [...M, "agent"];

function Protected() {
  const loc = useLocation();
  return (
    <>
      <Show when="signed-in">
        <MeProvider>
          <GpsProvider>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route element={<Gate allow={STAFF}><AppShell /></Gate>}>
                <Route path="/manager" element={<Gate allow={M}><ManagerDashboard /></Gate>} />
                <Route path="/agent" element={<Gate allow={["agent"]}><AgentDashboard /></Gate>} />
                <Route path="/upload" element={<Gate allow={M}><UploadCases /></Gate>} />
                <Route path="/cases" element={<CaseManagement />} />
                <Route path="/cases/:id" element={<CaseDetail />} />
                <Route path="/allocation" element={<Gate allow={M}><Allocation /></Gate>} />
                <Route path="/agents" element={<Gate allow={M}><Agents /></Gate>} />
                <Route path="/analytics" element={<Gate allow={M}><Analytics /></Gate>} />
                <Route path="/reports" element={<Gate allow={M}><Reports /></Gate>} />
                <Route path="/audit" element={<Gate allow={M}><AuditLogs /></Gate>} />
                <Route path="/settings" element={<SettingsPage />} />
                <Route path="/profile" element={<SettingsPage profileOnly />} />
                <Route path="/history/:kind" element={<History />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </GpsProvider>
        </MeProvider>
      </Show>
      <Show when="signed-out"><Navigate to="/sign-in" replace state={{ from: loc.pathname }} /></Show>
    </>
  );
}

export default function App() {
  const [theme] = useTheme();
  return (
    <BrowserRouter>
      <ClerkAuthProvider>
        <Routes>
          <Route path="/pay/:token" element={<PublicPay />} />
          <Route path="/sign-in/*" element={<AuthLayout><SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /></AuthLayout>} />
          <Route path="/sign-up/*" element={<AuthLayout><SignUp routing="path" path="/sign-up" signInUrl="/sign-in" /></AuthLayout>} />
          <Route path="/*" element={<Protected />} />
        </Routes>
      </ClerkAuthProvider>
      <Toaster theme={theme === "light" ? "light" : "dark"} richColors position="top-right" />
    </BrowserRouter>
  );
}
