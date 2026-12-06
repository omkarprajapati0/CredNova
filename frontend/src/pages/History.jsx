import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { PhoneCall, MapPin, Wallet, Receipt } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, PageHeader, LoadingBlock, ErrorState, EmptyState, StatusBadge } from "@/components/common";
import ReceiptDialog from "@/components/case/ReceiptDialog";
import { useApi, apiError } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { inr, fmtDateTime, label } from "@/lib/format";

const CONF = {
  calls: { title: "Call History", icon: PhoneCall, path: "/my/calls" },
  visits: { title: "Visit Logs", icon: MapPin, path: "/my/visits" },
  payments: { title: "Payment History", icon: Wallet, path: "/payments" },
};

export default function History() {
  const { kind } = useParams();
  const api = useApi();
  const c = CONF[kind] || CONF.calls;
  const [receipt, setReceipt] = useState(null);
  const q = useQuery({ queryKey: ["history", kind], queryFn: async () => (await api.get(c.path)).data, refetchInterval: useRealtimeInterval(30000) });
  return (
    <div>
      <PageHeader title={c.title} subtitle="Your recorded field and recovery activity" />
      <GlassCard icon={c.icon} title={`${q.data?.length ?? 0} records`} testId={`history-${kind}`}>
        {q.isLoading ? <LoadingBlock rows={6} /> : q.error ? <ErrorState message={apiError(q.error)} /> : q.data.length === 0 ? <EmptyState title="No records yet" /> : (
          <ul className="divide-y divide-white/5">
            {q.data.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-3 text-sm" data-testid={`history-row-${r.id}`}>
                <Link to={`/cases/${r.case_id}`} className="font-semibold text-violet-300">{r.case_number}</Link>
                <span className="text-slate-200">{r.customer_name}</span>
                {kind === "calls" && <><span className="rounded bg-white/5 px-2 py-0.5 text-xs">{label(r.outcome)}</span><span className="min-w-[12rem] flex-1 text-xs text-slate-400">{r.notes}</span><span className="text-xs text-slate-500">{fmtDateTime(r.created_at)}</span></>}
                {kind === "visits" && <><StatusBadge status={r.status} /><span className="min-w-[12rem] flex-1 text-xs text-slate-400">{r.address}{r.checkin_at && ` · checked in ${fmtDateTime(r.checkin_at)}`}{r.distance_km != null && ` (${r.distance_km} km)`}</span><span className="text-xs text-slate-500">{fmtDateTime(r.scheduled_at)}</span></>}
                {kind === "payments" && <><span className="tnum font-semibold">{inr(r.amount)}</span><StatusBadge status={r.status} /><span className="text-[10px] uppercase text-amber-300">{r.mode === "demo_seed" ? "sample" : "sandbox"}</span><span className="min-w-[12rem] flex-1 text-xs text-slate-500">{r.transaction_id} · {fmtDateTime(r.payment_date || r.created_at)}</span>
                  {["successful", "refunded"].includes(r.status) && <Button size="sm" variant="ghost" onClick={() => setReceipt(r.id)} data-testid={`history-receipt-${r.id}`}><Receipt className="mr-1 h-3.5 w-3.5" />Receipt</Button>}</>}
              </li>
            ))}
          </ul>
        )}
      </GlassCard>
      {receipt && <ReceiptDialog paymentId={receipt} onClose={() => setReceipt(null)} />}
    </div>
  );
}
