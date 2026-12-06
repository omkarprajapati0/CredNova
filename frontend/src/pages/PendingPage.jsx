import { useClerk } from "@clerk/react";
import { Hourglass } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useMe } from "@/context/AppContext";

export default function PendingPage() {
  const { signOut } = useClerk();
  const { me, refetch } = useMe();
  return (
    <div className="grid min-h-screen place-items-center p-6">
      <div className="glass max-w-md p-8 text-center" data-testid="pending-approval-card">
        <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-full bg-amber-500/10"><Hourglass className="h-6 w-6 text-amber-300" /></div>
        <h1 className="text-xl font-bold text-white">Awaiting access approval</h1>
        <p className="mt-2 text-sm text-slate-400">
          You're signed in as <b className="text-slate-200">{me?.email}</b>. Your managers have been notified. Once a manager approves you as a Field Agent, tap "Check again" to enter CredNova.
        </p>
        <div className="mt-6 flex justify-center gap-2">
          <Button variant="outline" onClick={() => refetch()} data-testid="pending-refresh-btn">Check again</Button>
          <Button variant="ghost" onClick={() => signOut({ redirectUrl: "/sign-in" })} data-testid="pending-signout-btn">Sign out</Button>
        </div>
      </div>
    </div>
  );
}
