import { useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FlaskConical, CheckCircle2, XCircle, Clock, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LoadingBlock, ErrorState, Spinner } from "@/components/common";
import { publicApi, apiError } from "@/lib/api";
import { inr, fmtDateTime } from "@/lib/format";

export default function PublicPay() {
  const { token } = useParams();
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const q = useQuery({ queryKey: ["pay", token], queryFn: async () => (await publicApi.get(`/public/pay/${token}`)).data, retry: false });
  const act = async (outcome) => {
    setBusy(outcome); setMsg("");
    try {
      const r = (await publicApi.post(`/public/pay/${token}/simulate`, { outcome })).data;
      if (r.message) setMsg(r.message);
      q.refetch();
    } catch (e) { setMsg(apiError(e)); } finally { setBusy(""); }
  };
  const p = q.data;
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <div className="glass w-full max-w-md p-6" data-testid="public-pay-card">
        <div className="mb-4 flex items-center justify-between">
          <div className="text-xl font-extrabold text-white">Recover<span className="text-violet-400">IQ</span> <span className="text-sm font-medium text-slate-400">Pay</span></div>
          <span className="flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-300" data-testid="sandbox-badge"><FlaskConical className="h-3 w-3" />Sandbox simulation</span>
        </div>
        {q.isLoading ? <LoadingBlock rows={3} /> : q.error ? <ErrorState message={apiError(q.error)} /> : (
          <>
            <p className="text-sm text-slate-400">Hello {p.customer_first_name}, payment for loan {p.loan_number}</p>
            <div className="tnum my-4 text-4xl font-bold text-white" data-testid="pay-amount">{inr(p.amount)}</div>
            <div className="mb-4 text-xs text-slate-500">Transaction {p.transaction_id}</div>
            {p.status === "pending" && (
              <>
                <p className="mb-4 rounded-lg bg-white/5 p-3 text-xs text-slate-400">This is a simulated gateway for demonstration. No real card, UPI or bank details are collected and no money moves. Choose an outcome to send a signed webhook to RecoverIQ, which verifies it on the server.</p>
                <div className="grid gap-2">
                  <Button onClick={() => act("success")} disabled={!!busy} className="bg-emerald-600 hover:bg-emerald-500" data-testid="sim-pay-success">{busy === "success" ? <Spinner className="mr-2" /> : <CheckCircle2 className="mr-2 h-4 w-4" />}Simulate successful payment</Button>
                  <Button onClick={() => act("pending")} disabled={!!busy} variant="outline" data-testid="sim-pay-pending"><Clock className="mr-2 h-4 w-4" />Simulate gateway still processing</Button>
                  <Button onClick={() => act("failure")} disabled={!!busy} variant="outline" className="border-red-500/40 text-red-300" data-testid="sim-pay-failure">{busy === "failure" ? <Spinner className="mr-2" /> : <XCircle className="mr-2 h-4 w-4" />}Simulate failed payment</Button>
                </div>
              </>
            )}
            {p.status === "successful" && (
              <div className="rounded-xl bg-emerald-500/10 p-4 text-sm text-emerald-200" data-testid="pay-status-successful">
                <ShieldCheck className="mb-2 h-6 w-6" />Payment verified (simulated). Receipt <b>{p.receipt_number}</b> · {fmtDateTime(p.paid_at)}
              </div>
            )}
            {p.status === "failed" && <div className="rounded-xl bg-red-500/10 p-4 text-sm text-red-200" data-testid="pay-status-failed">Payment failed (simulated). Please contact your recovery agent for a new link.</div>}
            {p.status === "refunded" && <div className="rounded-xl bg-white/5 p-4 text-sm text-slate-300">This payment was refunded.</div>}
            {msg && <p className="mt-3 text-xs text-slate-300" data-testid="pay-message">{msg}</p>}
          </>
        )}
      </div>
    </div>
  );
}
