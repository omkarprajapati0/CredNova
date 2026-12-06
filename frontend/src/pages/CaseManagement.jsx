import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { DropdownMenuItem } from "@/components/ui/dropdown-menu";
import { GlassCard, PageHeader, ConfirmDialog, Field, Spinner } from "@/components/common";
import CasesTable from "@/components/case/CasesTable";
import { useApi, apiError } from "@/lib/api";
import { useMe } from "@/context/AppContext";

const FIELDS = [
  ["customer_code", "Customer ID", "text"], ["customer_name", "Customer Name", "text"], ["loan_number", "Loan Number", "text"],
  ["outstanding", "Outstanding Amount (₹)", "number"], ["emi_due_date", "EMI Due Date", "date"], ["dpd", "DPD", "number"],
  ["phone", "Phone Number", "tel"], ["email", "Email", "email"], ["pin_code", "PIN Code", "text"],
  ["address", "Customer Address (optional)", "text"], ["payment_history", "Previous Payment History", "text"],
];
const EDIT_FIELDS = ["customer_name", "phone", "email", "pin_code", "dpd", "emi_due_date", "address", "sms_opt_in"];

function clientErrors(f, keys) {
  const e = {};
  keys.forEach((k) => { if (k !== "payment_history" && !String(f[k] ?? "").trim()) e[k] = "Required"; });
  if (f.phone && !/^[6-9]\d{9}$/.test(f.phone)) e.phone = "10-digit mobile number";
  if (f.pin_code && !/^\d{6}$/.test(f.pin_code)) e.pin_code = "6 digits";
  if (f.email && !/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(f.email)) e.email = "Invalid email";
  if (f.outstanding !== undefined && f.outstanding !== "" && Number(f.outstanding) <= 0) e.outstanding = "Must be > 0";
  return e;
}

function CaseForm({ open, onOpenChange, initial, caseId }) {
  const api = useApi();
  const qc = useQueryClient();
  const editing = !!caseId;
  const keys = editing ? EDIT_FIELDS : [...FIELDS.map((x) => x[0]), "sms_opt_in"];
  const [f, setF] = useState(initial || {});
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const save = async () => {
    const e = clientErrors(f, keys);
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      const values = Object.fromEntries(keys.map((k) => [k, k === "sms_opt_in" ? !!f[k] : String(f[k] ?? "")]));
      if (editing) await api.put(`/cases/${caseId}`, { ...values, dpd: Number(f.dpd) });
      else await api.post("/cases", values);
      toast.success(editing ? "Case updated and re-scored" : "Case created and risk-scored");
      qc.invalidateQueries();
      onOpenChange(false);
    } catch (err) { toast.error(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto border-slate-700 bg-[#0d1329] sm:max-w-2xl" data-testid="case-form-dialog">
        <DialogHeader><DialogTitle>{editing ? "Edit customer record" : "Manual case entry"}</DialogTitle><DialogDescription>All fields are validated on the server as well.</DialogDescription></DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.filter(([k]) => keys.includes(k)).map(([k, l, t]) => (
            <Field key={k} label={l} error={errors[k]}>
              <Input type={t} value={f[k] ?? ""} onChange={(e) => setF((o) => ({ ...o, [k]: e.target.value }))} data-testid={`case-form-${k}`} className="h-10 border-slate-700 bg-[#0b1024]"
                placeholder={k === "payment_history" ? "e.g. P,P,M,P,M,P or Good/Average/Poor" : ""} />
            </Field>
          ))}
        </div>
        <label className="flex items-start gap-2 text-sm text-slate-300">
          <input type="checkbox" checked={!!f.sms_opt_in} onChange={(e) => setF((o) => ({ ...o, sms_opt_in: e.target.checked }))} data-testid="case-form-sms-opt-in" />
          Customer has explicitly consented to receive SMS reminders
        </label>
        <DialogFooter><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={save} disabled={busy} className="bg-violet-600 hover:bg-violet-500" data-testid="case-form-submit">{busy && <Spinner className="mr-2" />}Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function CaseManagement() {
  const api = useApi();
  const qc = useQueryClient();
  const { isManager, isL2 } = useMe();
  const [form, setForm] = useState(null);
  // Lists only carry masked phone/email; load the full record for editing.
  const openEdit = async (id) => {
    try { const d = (await api.get(`/cases/${id}`)).data; setForm({ id, initial: { ...d.case } }); }
    catch (e) { toast.error(apiError(e)); }
  };
  const [del, setDel] = useState(null);
  const agents = useQuery({ queryKey: ["agents"], enabled: !!isManager, queryFn: async () => (await api.get("/agents")).data });
  const doDelete = async () => {
    try { await api.delete(`/cases/${del.id}`); toast.success(`${del.case_number} deleted`); qc.invalidateQueries(); } catch (e) { toast.error(apiError(e)); }
    setDel(null);
  };
  const rowActions = isManager ? (c) => (
    <>
      <DropdownMenuItem onClick={() => openEdit(c.id)} data-testid={`case-edit-${c.case_number}`}>Edit record</DropdownMenuItem>
      {isL2 && <DropdownMenuItem className="text-red-300" onClick={() => setDel(c)} data-testid={`case-delete-${c.case_number}`}>Delete</DropdownMenuItem>}
    </>
  ) : undefined;
  return (
    <div>
      <PageHeader title={isManager ? "Case Management" : "My Cases"} subtitle={isManager ? "Every recovery case, prioritised by AI risk score and DPD" : "Cases assigned to you"}
        actions={isManager && <Button onClick={() => setForm({ initial: {} })} className="bg-violet-600 hover:bg-violet-500" data-testid="manual-entry-btn"><Plus className="mr-1.5 h-4 w-4" />Manual entry</Button>} />
      <GlassCard><CasesTable pageSize={15} rowActions={rowActions} agents={agents.data || []} initialStatus={isManager ? "active" : ""} /></GlassCard>
      {form && <CaseForm open onOpenChange={(o) => !o && setForm(null)} initial={form.initial} caseId={form.id} />}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} destructive title={`Delete ${del?.case_number}?`} confirmText="Delete case"
        description="This permanently removes the case, its loan and its activity trail. Cases with verified payments cannot be deleted." onConfirm={doDelete} />
    </div>
  );
}
