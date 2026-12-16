import { useRef } from "react";
import { FEE_ITEMS, LEGACY_ITEMS } from "./feeItems";

/* ─────────────────────────────────────────────────────────────
   FeeBill — a printable "Fee Statement" for one student/term.
   Self-contained (own CSS) so it looks the same on screen and in print.

   <FeeBill fee={fee} school={SCHOOL_INFO} termLabel="Term 1" />
   <FeeBillModal fee={fee} school={SCHOOL_INFO} termLabel="Term 1"
                 onClose={...} onDownloadPdf={...} />

   `fee` is one record from /fees/summary/ (FeeSerializer): amount,
   book_user_fee, workbook_fee, arrears, discount, total_amount, paid,
   balance, credit_balance, student_name, admission_number, class_name,
   term, year, transactions[].
───────────────────────────────────────────────────────────── */

const money = (v) =>
  `GHS ${Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const FEE_BILL_CSS = `
.fb-sheet{font-family:Arial,Helvetica,sans-serif;color:#1e293b;background:#fff;width:100%;max-width:760px;margin:0 auto;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.fb-head{background:#0f2747;color:#fff;display:flex;align-items:center;gap:16px;padding:16px 20px;border-bottom:4px solid #e0a526}
.fb-logo{width:72px;height:72px;border-radius:50%;background:#fff;border:3px solid #e0a526;object-fit:contain;padding:3px;flex-shrink:0}
.fb-school{flex:1;text-align:center}
.fb-school h1{margin:0;font-family:Georgia,'Times New Roman',serif;font-size:24px;letter-spacing:.04em}
.fb-motto{font-style:italic;font-size:11px;color:#f3c85a;margin-top:3px}
.fb-contact{font-size:10.5px;color:#dbeafe;margin-top:3px}
.fb-spacer{width:72px;flex-shrink:0}
.fb-title{display:flex;justify-content:space-between;align-items:center;padding:12px 20px;background:#f8fafc;border-bottom:1px solid #e2e8f0}
.fb-title b{font-size:15px;color:#0f2747;letter-spacing:.06em}
.fb-title span{font-size:12px;color:#64748b}
.fb-body{padding:16px 20px}
.fb-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 24px;margin-bottom:16px}
.fb-info{display:flex;justify-content:space-between;font-size:12px;padding:6px 0;border-bottom:1px dotted #cbd5e1}
.fb-info span{color:#64748b}
.fb-info b{color:#0f172a;text-align:right}
.fb-h{font-size:11px;font-weight:700;letter-spacing:.1em;color:#fff;background:#1e40af;padding:5px 10px;border-radius:4px;margin:6px 0 0}
.fb-table{width:100%;border-collapse:collapse;font-size:12.5px}
.fb-table td{padding:7px 10px;border-bottom:1px solid #e2e8f0}
.fb-table td:last-child{text-align:right;font-variant-numeric:tabular-nums}
.fb-table tr.fb-alt td{background:#f8fafc}
.fb-neg td:last-child{color:#15803d}
.fb-arr td:last-child{color:#dc2626}
.fb-total td{background:#dbeafe;font-weight:700;color:#0f2747;border-top:2px solid #1e3a5f;font-size:13.5px}
.fb-paid td:last-child{color:#15803d;font-weight:600}
.fb-bal td{font-weight:700;font-size:14px}
.fb-bal-due td{background:#fee2e2;color:#dc2626}
.fb-bal-clear td{background:#dcfce7;color:#15803d}
.fb-badge{margin:14px 0 4px;text-align:center;font-weight:700;font-size:13px;padding:9px;border-radius:6px;border:1.5px solid}
.fb-badge-due{background:#fee2e2;color:#dc2626;border-color:#dc2626}
.fb-badge-clear{background:#dcfce7;color:#15803d;border-color:#15803d}
.fb-hist{width:100%;border-collapse:collapse;font-size:11.5px;margin-top:2px}
.fb-hist th{text-align:left;color:#64748b;font-weight:600;padding:5px 10px;border-bottom:1px solid #cbd5e1}
.fb-hist th:last-child,.fb-hist td:last-child{text-align:right}
.fb-hist td{padding:5px 10px;border-bottom:1px solid #f1f5f9}
.fb-foot{border-top:1px solid #e2e8f0;padding:10px 20px 14px;text-align:center;font-size:10.5px;color:#94a3b8;line-height:1.5}
.fb-sign{display:flex;justify-content:flex-end;padding:22px 20px 14px}
.fb-sign div{width:200px;border-top:1px solid #94a3b8;text-align:center;font-size:10.5px;color:#475569;padding-top:4px}
@media (max-width:560px){.fb-grid{grid-template-columns:1fr}.fb-school h1{font-size:18px}.fb-logo,.fb-spacer{width:54px;height:54px}}
`;

export const FeeBill = ({ fee, school, termLabel }) => {
  if (!fee) return null;
  const total   = Number(fee.total_amount ?? 0);
  const paid    = Number(fee.paid ?? 0);
  const balance = Number(fee.balance ?? total - paid);
  const isClear = balance <= 0;
  const credit  = Number(fee.credit_balance ?? Math.max(0, -balance));
  const discount = Number(fee.discount || 0);

  // Arrears first, then each charge (tuition always; the rest only when charged)
  const lines = [];
  if (Number(fee.arrears) > 0) lines.push(["Arrears Carried Forward", fee.arrears, "fb-arr"]);
  [...FEE_ITEMS, ...LEGACY_ITEMS].forEach((item) => {
    if (item.key === "amount" || Number(fee[item.key]) > 0) lines.push([item.label, fee[item.key]]);
  });
  if (discount > 0) lines.push(["Discount", -discount, "fb-neg"]);

  const payments = (fee.transactions || []).filter((t) => !t.is_void).slice().reverse();

  return (
    <div className="fb-sheet">
      <style>{FEE_BILL_CSS}</style>

      <div className="fb-head">
        {school?.logoUrl
          ? <img className="fb-logo" src={school.logoUrl} alt="" onError={(e) => { e.currentTarget.style.visibility = "hidden"; }} />
          : <div className="fb-spacer" />}
        <div className="fb-school">
          <h1>{school?.name}</h1>
          {school?.motto && <div className="fb-motto">Motto: {school.motto}</div>}
          <div className="fb-contact">
            {[school?.address, school?.email && `Email: ${school.email}`].filter(Boolean).join("  |  ")}
          </div>
        </div>
        <div className="fb-spacer" />
      </div>

      <div className="fb-title">
        <b>FEE STATEMENT</b>
        <span>{termLabel}{fee.year ? `, ${fee.year}` : ""}</span>
      </div>

      <div className="fb-body">
        <div className="fb-grid">
          <div>
            <div className="fb-info"><span>Student</span><b>{fee.student_name}</b></div>
            <div className="fb-info"><span>Admission No.</span><b>{fee.admission_number}</b></div>
          </div>
          <div>
            <div className="fb-info"><span>Class</span><b>{fee.class_name || "—"}</b></div>
            <div className="fb-info"><span>Term / Year</span><b>{termLabel} {fee.year}</b></div>
          </div>
        </div>

        <div className="fb-h">FEE BREAKDOWN</div>
        <table className="fb-table">
          <tbody>
            {lines.map(([label, value, cls], i) => (
              <tr key={label} className={`${i % 2 ? "fb-alt" : ""} ${cls || ""}`}>
                <td>{label}</td>
                <td>{Number(value) < 0 ? `-${money(Math.abs(value))}` : money(value)}</td>
              </tr>
            ))}
            <tr className="fb-total"><td>TOTAL DUE</td><td>{money(total)}</td></tr>
            <tr className="fb-paid"><td>Amount Paid</td><td>{money(paid)}</td></tr>
            <tr className={`fb-bal ${isClear ? "fb-bal-clear" : "fb-bal-due"}`}>
              <td>{balance < 0 ? "CREDIT FOR MANUAL REFUND" : "OUTSTANDING BALANCE"}</td>
              <td>{money(balance < 0 ? credit : balance)}</td>
            </tr>
          </tbody>
        </table>

        <div className={`fb-badge ${isClear ? "fb-badge-clear" : "fb-badge-due"}`}>
          {isClear ? "✓  FULLY PAID — Thank you!" : `OUTSTANDING BALANCE:  ${money(balance)}`}
        </div>

        {payments.length > 0 && (
          <>
            <div className="fb-h" style={{ marginTop: 14 }}>PAYMENTS RECEIVED</div>
            <table className="fb-hist">
              <thead><tr><th>Date</th><th>Note</th><th>Amount</th></tr></thead>
              <tbody>
                {payments.map((t) => (
                  <tr key={t.id}>
                    <td>{(t.created_at_display || "").split(",").slice(0, 2).join(",")}</td>
                    <td>{t.note || "—"}</td>
                    <td>{money(t.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>

      <div className="fb-sign"><div>Bursar / Headmaster's Signature</div></div>
      <div className="fb-foot">
        Please ensure all fees are settled before the end of term. Thank you for choosing {school?.name}.
        <br />For enquiries, contact the school bursar.
      </div>
    </div>
  );
};

/* Opens the browser print dialog for the bill currently shown. */
const printBill = (node, title) => {
  if (!node) return;
  const win = window.open("", "_blank", "width=900,height=1000");
  if (!win) return;
  win.document.open();
  win.document.write(
    `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>
     <style>@page{size:A4;margin:10mm}body{margin:0;padding:0}.fb-sheet{border:none!important;max-width:none!important}</style>
     </head><body>${node.outerHTML}<script>window.onload=function(){window.print()}</script></body></html>`
  );
  win.document.close();
};

export const FeeBillModal = ({ fee, school, termLabel, onClose, onDownloadPdf }) => {
  const ref = useRef(null);
  if (!fee) return null;
  return (
    <div
      className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 overflow-y-auto p-4"
      onClick={onClose}
    >
      <div className="max-w-3xl mx-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <p className="text-white text-sm font-medium">Fee bill preview · {fee.student_name}</p>
          <div className="flex gap-2">
            <button
              onClick={() => printBill(ref.current?.firstChild, `Fee bill - ${fee.student_name}`)}
              className="px-3 py-1.5 rounded-lg bg-white text-slate-700 text-sm font-medium hover:bg-slate-100"
            >
              🖨️ Print
            </button>
            {onDownloadPdf && (
              <button
                onClick={onDownloadPdf}
                className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
              >
                Download PDF
              </button>
            )}
            <button
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg bg-slate-800 text-white text-sm font-medium hover:bg-slate-900"
            >
              Close
            </button>
          </div>
        </div>
        <div ref={ref}>
          <FeeBill fee={fee} school={school} termLabel={termLabel} />
        </div>
      </div>
    </div>
  );
};

export default FeeBill;