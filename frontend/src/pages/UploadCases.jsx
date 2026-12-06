import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Papa from "papaparse";
import { toast } from "sonner";
import { UploadCloud, FileSpreadsheet, CheckCircle2, AlertTriangle, Copy, Download, History } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassCard, PageHeader, ConfirmDialog, EmptyState, Spinner, StatusBadge } from "@/components/common";
import { useApi, apiError } from "@/lib/api";
import { inr, fmtDateTime } from "@/lib/format";

const REQUIRED = ["Customer ID", "Customer Name", "Loan Number", "Outstanding Amount", "EMI Due Date", "DPD", "Phone Number", "Email", "PIN Code", "Previous Payment History"];
const ROW_STYLE = { valid: "text-emerald-300", duplicate: "text-amber-300", error: "text-red-300" };

export default function UploadCases() {
  const api = useApi();
  const qc = useQueryClient();
  const input = useRef();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [result, setResult] = useState(null);
  const [summary, setSummary] = useState(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("all");
  const [confirmReimport, setConfirmReimport] = useState(false);
  const history = useQuery({ queryKey: ["imports"], queryFn: async () => (await api.get("/imports")).data });

  const pick = (f) => {
    setResult(null); setSummary(null); setFilter("all");
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".csv")) { toast.error("Please choose a .csv file"); return; }
    if (f.size > 2 * 1024 * 1024) { toast.error("File is larger than 2 MB"); return; }
    setFile(f);
    Papa.parse(f, { header: true, preview: 6, skipEmptyLines: true, complete: (r) => setPreview({ fields: r.meta.fields || [], rows: r.data }) });
  };

  const validate = async () => {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      setResult((await api.post("/imports/validate", fd)).data);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  const commit = async (reimport = false) => {
    setBusy(true);
    try {
      const s = (await api.post(`/imports/${result.batch_id}/commit`, { confirm_reimport: reimport })).data;
      setSummary(s);
      toast.success(`Imported ${s.imported} case(s)`);
      qc.invalidateQueries();
    } catch (e) {
      if (e.response?.status === 409 && result.previously_imported && !reimport) setConfirmReimport(true);
      else toast.error(apiError(e));
    } finally { setBusy(false); }
  };

  const missingCols = preview ? REQUIRED.filter((c) => !preview.fields.some((f) => f.toLowerCase().replace(/[^a-z]/g, "") === c.toLowerCase().replace(/[^a-z]/g, "") || (c === "Phone Number" && f.toLowerCase() === "phone"))) : [];
  const rows = (result?.rows || []).filter((r) => filter === "all" || r.status === filter);

  return (
    <div className="space-y-5">
      <PageHeader title="Upload Cases" subtitle="Import overdue accounts from CSV — validated, de-duplicated and risk-scored on import"
        actions={<Button variant="outline" asChild><a href="/sample_overdue_accounts.csv" download data-testid="download-sample-csv"><Download className="mr-1.5 h-4 w-4" />Sample CSV</a></Button>} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <GlassCard title="1 · Select file" icon={UploadCloud} className="lg:col-span-2" testId="upload-step-select">
          <div onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]); }} onClick={() => input.current.click()}
            className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-violet-500/30 bg-violet-500/5 p-10 text-center transition-colors hover:border-violet-400/60" data-testid="csv-dropzone">
            <FileSpreadsheet className="h-10 w-10 text-violet-300" />
            <p className="text-sm font-semibold text-white">{file ? file.name : "Drop a CSV here or click to browse"}</p>
            <p className="text-xs text-slate-400">UTF-8 · max 2 MB · up to 5,000 rows</p>
            <input ref={input} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => pick(e.target.files[0])} data-testid="csv-file-input" />
          </div>
          {preview && (
            <div className="mt-4">
              <p className="label-xs mb-2">Preview (first {preview.rows.length} rows)</p>
              {missingCols.length > 0 && <p className="mb-2 rounded-lg bg-red-500/10 p-2 text-xs text-red-300" data-testid="missing-columns-msg">Missing required columns: {missingCols.join(", ")}</p>}
              <div className="overflow-x-auto rounded-lg border border-white/5">
                <table className="w-full text-xs"><thead><tr className="bg-white/[.03]">{preview.fields.map((f) => <th key={f} className="whitespace-nowrap px-2 py-1.5 text-left text-slate-400">{f}</th>)}</tr></thead>
                  <tbody>{preview.rows.map((r, i) => <tr key={i} className="border-t border-white/5">{preview.fields.map((f) => <td key={f} className="whitespace-nowrap px-2 py-1.5 text-slate-300">{r[f]}</td>)}</tr>)}</tbody></table>
              </div>
              <Button className="mt-4 bg-violet-600 hover:bg-violet-500" onClick={validate} disabled={busy || missingCols.length > 0} data-testid="validate-csv-btn">{busy && !result && <Spinner className="mr-2" />}2 · Validate on server</Button>
            </div>
          )}
        </GlassCard>
        <GlassCard title="Required columns" testId="required-columns">
          <ol className="space-y-1.5 text-xs text-slate-300">{REQUIRED.map((c, i) => <li key={c}><span className="tnum mr-2 text-slate-500">{i + 1}.</span>{c}</li>)}</ol>
          <p className="mt-3 text-[11px] text-slate-500">Optional CSV columns: Customer Address and SMS Opt-in (yes/no). An address enables street-level geocoding when Mapbox is configured. SMS is sent only when explicit opt-in is recorded. Dates: YYYY-MM-DD or DD/MM/YYYY. Payment history: P/M tokens or Good / Average / Poor. Duplicate loan numbers are never imported twice.</p>
        </GlassCard>
      </div>
      {result && (
        <GlassCard title="3 · Review rows" icon={CheckCircle2} testId="validation-results"
          action={<div className="flex gap-1">{[["all", `All ${result.total}`], ["valid", `Valid ${result.summary.valid}`], ["duplicate", `Duplicates ${result.summary.duplicate}`], ["error", `Errors ${result.summary.error}`]].map(([v, l]) => <button key={v} onClick={() => setFilter(v)} data-testid={`rows-filter-${v}`} className={`rounded-full px-3 py-1 text-xs font-semibold ${filter === v ? "nav-active text-white" : "text-slate-400 hover:text-white"}`}>{l}</button>)}</div>}>
          {result.previously_imported && <p className="mb-3 flex items-center gap-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-200" data-testid="reimport-warning"><Copy className="h-4 w-4" />This exact file was already imported on {fmtDateTime(result.previously_imported.created_at)}. Existing loans will be skipped.</p>}
          <div className="max-h-[420px] overflow-auto rounded-lg border border-white/5">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-[#0d1329]"><tr className="text-left text-slate-400"><th className="px-3 py-2">Row</th><th>Status</th><th>Customer</th><th>Loan</th><th className="text-right">Amount</th><th className="px-3">Issues</th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.row} className="border-t border-white/5" data-testid={`validation-row-${r.row}`}>
                  <td className="tnum px-3 py-2 text-slate-500">{r.row}</td><td className={`font-semibold capitalize ${ROW_STYLE[r.status]}`}>{r.status}</td>
                  <td className="text-slate-200">{r.record.customer_name || "—"} <span className="text-slate-500">{r.record.customer_code}</span></td>
                  <td className="font-mono text-slate-300">{r.record.loan_number || "—"}</td><td className="tnum text-right">{r.record.outstanding ? inr(r.record.outstanding) : "—"}</td>
                  <td className="px-3 text-slate-400">{[...r.errors, r.duplicate].filter(Boolean).join(" · ") || "—"}</td>
                </tr>))}</tbody>
            </table>
          </div>
          {!summary && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <Button className="bg-emerald-600 hover:bg-emerald-500" onClick={() => commit(false)} disabled={busy || result.summary.valid === 0} data-testid="commit-import-btn">{busy && <Spinner className="mr-2" />}4 · Import {result.summary.valid} valid row(s)</Button>
              <span className="text-xs text-slate-400"><AlertTriangle className="mr-1 inline h-3.5 w-3.5 text-amber-400" />{result.summary.error} error and {result.summary.duplicate} duplicate row(s) will not be imported.</span>
            </div>
          )}
          {summary && (
            <div className="mt-4 grid gap-3 sm:grid-cols-3" data-testid="import-summary">
              <div className="rounded-xl bg-emerald-500/10 p-4"><div className="tnum text-2xl font-bold text-emerald-300">{summary.imported}</div><div className="text-xs text-slate-400">Imported & risk-scored</div></div>
              <div className="rounded-xl bg-amber-500/10 p-4"><div className="tnum text-2xl font-bold text-amber-300">{summary.skipped_duplicates}</div><div className="text-xs text-slate-400">Skipped duplicates</div></div>
              <div className="rounded-xl bg-red-500/10 p-4"><div className="tnum text-2xl font-bold text-red-300">{summary.failed}</div><div className="text-xs text-slate-400">Failed validation</div></div>
              <div className="sm:col-span-3 flex gap-2"><Button asChild size="sm"><Link to="/allocation" data-testid="goto-allocation-btn">Allocate new cases →</Link></Button><Button asChild size="sm" variant="outline"><Link to="/cases">View cases</Link></Button></div>
            </div>
          )}
        </GlassCard>
      )}
      <GlassCard title="Import history" icon={History} testId="import-history">
        {(history.data || []).length === 0 ? <EmptyState title="No imports yet" /> : (
          <ul className="divide-y divide-white/5 text-sm">{history.data.map((b) => (
            <li key={b.id} className="flex flex-wrap items-center gap-3 py-2.5"><span className="font-medium text-slate-200">{b.file_name}</span><StatusBadge status={b.status === "committed" ? "completed" : "pending"} />
              <span className="text-xs text-slate-500">{fmtDateTime(b.created_at)} · {b.created_by_name}</span>
              {b.summary && <span className="text-xs text-slate-400">{b.summary.imported} imported · {b.summary.skipped_duplicates} skipped · {b.summary.failed} failed</span>}</li>))}</ul>
        )}
      </GlassCard>
      <ConfirmDialog open={confirmReimport} onOpenChange={setConfirmReimport} title="Import this file again?" description="This exact file was imported before. Only rows whose loan numbers are not yet in CredNova will be added."
        confirmText="Import new rows" onConfirm={() => { setConfirmReimport(false); commit(true); }} />
    </div>
  );
}
