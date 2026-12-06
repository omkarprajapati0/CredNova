import { useQuery } from "@tanstack/react-query";
import { Printer, FlaskConical } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { LoadingBlock, ErrorState } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { inr, fmtDateTime, label } from "@/lib/format";

export default function ReceiptDialog({ paymentId, onClose }) {
  const api = useApi();
  const q = useQuery({ queryKey: ["receipt", paymentId], queryFn: async () => (await api.get(`/payments/${paymentId}/receipt`)).data });
  const p = q.data;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="border-slate-700 bg-[#0d1329] sm:max-w-md" data-testid="receipt-dialog">
        <DialogHeader><DialogTitle>Payment receipt</DialogTitle></DialogHeader>
        {q.isLoading ? <LoadingBlock /> : q.error ? <ErrorState message={apiError(q.error)} /> : (
          <div className="print-area space-y-3 text-sm">
            <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-xs text-amber-200">
              <FlaskConical className="h-4 w-4" />{p.mode === "demo_seed" ? "SAMPLE DATA – not a real transaction" : "SIMULATED SANDBOX PAYMENT – not a real transaction"}
            </div>
            {[["Receipt no.", p.receipt_number], ["Transaction ID", p.transaction_id], ["Gateway reference", p.transaction_reference], ["Customer", p.customer_name],
              ["Case", p.case_number], ["Loan", p.loan_number], ["Amount", inr(p.amount)], ["Status", label(p.status)], ["Paid at", fmtDateTime(p.payment_date)],
              ["Verified via", p.verification === "hmac_sha256_webhook" ? "Signed webhook (HMAC-SHA256)" : "Seeded record"], ["Channel", label(p.channel)]].map(([k, v]) => (
              <div key={k} className="flex justify-between border-b border-white/5 pb-1.5"><span className="text-slate-400">{k}</span><span className="text-right font-medium text-slate-100">{v || "—"}</span></div>
            ))}
            <Button onClick={() => window.print()} variant="outline" className="no-print w-full" data-testid="receipt-print-btn"><Printer className="mr-2 h-4 w-4" />Print receipt</Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
