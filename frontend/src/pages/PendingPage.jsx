import { useEffect, useState } from "react";
import { useClerk } from "@clerk/react";
import { Hourglass, Ban } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useMe } from "@/context/AppContext";
import { useApi } from "@/lib/api";

export default function PendingPage() {
  const { signOut } = useClerk();
  const { me, refetch } = useMe();
  const api = useApi();
  const [wanted, setWanted] = useState(() => sessionStorage.getItem("cn-portal") || me?.requested_role || "agent");

  useEffect(() => {
    const portal = sessionStorage.getItem("cn-portal");
    if (portal && !me?.rejected && portal !== me?.requested_role) {
      api.post("/me/access-request", { portal }).then(() => setWanted(portal)).catch(() => {});
    }
  }, [api, me?.requested_role, me?.rejected]);

  const manager = wanted === "manager";
  if (me?.rejected) {
    return (
      <div className="grid min-h-screen place-items-center p-6">
        <div className="glass max-w-md p-8 text-center" data-testid="access-declined-card">
          <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-full bg-red-500/10"><Ban className="h-6 w-6 text-red-300" /></div>
          <h1 className="text-xl font-bold text-white">Access request declined</h1>
          <p className="mt-2 text-sm text-slate-400" data-testid="access-declined-text">
            The request from <b className="text-slate-200">{me.email}</b> to use CredNova was declined by a manager.
            {me.reject_reason ? <> Reason: <b className="text-slate-200">{me.reject_reason}</b>.</> : null} If you think this is a mistake, contact your manager.
          </p>
          <div className="mt-6 flex justify-center gap-2">
            <Button variant="outline" onClick={() => refetch()} data-testid="pending-refresh-btn">Check again</Button>
            <Button variant="ghost" onClick={() => { sessionStorage.removeItem("cn-portal"); signOut({ redirectUrl: "/sign-in" }); }} data-testid="pending-signout-btn">Sign out</Button>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="grid min-h-screen place-items-center p-6">
      <div className="glass max-w-md p-8 text-center" data-testid="pending-approval-card">
        <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-full bg-amber-500/10"><Hourglass className="h-6 w-6 text-amber-300" /></div>
        <h1 className="text-xl font-bold text-white">Awaiting access approval</h1>
        <p className="mt-2 text-sm text-slate-400" data-testid="pending-approval-text">
          You're signed in as <b className="text-slate-200">{me?.email}</b> and asked for{" "}
          <b className="text-slate-200">{manager ? "Manager" : "Field Agent"}</b> access.{" "}
          {manager
            ? "A Level 2 manager has been notified and must approve manager access."
            : "Your managers have been notified and will approve you as a Field Agent."}{" "}
          Once approved, tap "Check again" to enter CredNova.
        </p>
        <div className="mt-6 flex justify-center gap-2">
          <Button variant="outline" onClick={() => refetch()} data-testid="pending-refresh-btn">Check again</Button>
          <Button variant="ghost" onClick={() => { sessionStorage.removeItem("cn-portal"); signOut({ redirectUrl: "/sign-in" }); }} data-testid="pending-signout-btn">Sign out</Button>
        </div>
      </div>
    </div>
  );
}
