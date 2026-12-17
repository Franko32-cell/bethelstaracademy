import { useEffect, useState } from "react";
import API from "../services/api";
import { FeeBillModal } from "./FeeBill";
import { printAllBills } from "./feeBillPrint";
import { FEE_ITEMS, emptyAssign as makeEmptyAssign, grossOf, invalidItem, itemsPayload, otherFeesOf } from "./feeItems";

const TERMS = [
  { value: "term1", label: "Term 1" },
  { value: "term2", label: "Term 2" },
  { value: "term3", label: "Term 3" },
];
const YEARS = [2027, 2026, 2025, 2024, 2023, 2022];
const STATUS_FILTERS = [
  { value: "",        label: "All"     },
  { value: "paid",    label: "Paid"    },
  { value: "partial", label: "Partial" },
  { value: "unpaid",  label: "Unpaid"  },
];
const TABS = ["Fee Records", "Assign to Class", "Assign to Student", "Receipts"];
const emptyAssign = makeEmptyAssign();

// Used on the printed receipt — keep these values aligned with the PDF view.
const API_ORIGIN = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const SCHOOL_INFO = {
  name: "BETHEL STAR ACADEMY",
  tagline: "POWER KNOWLEDGE WISDOM",
  motto: "Power, Knowledge and Wisdom",
  address: "P.O. Box 105, Darkuman",
  email: "bethelstaracademy@gmail.com",
  logoUrl: API_ORIGIN ? `${API_ORIGIN}/static/images/logo.jpeg` : "/static/images/logo.jpeg",
};

const todayISO = () => new Date().toISOString().slice(0, 10);
const asNumber = (value) => {
  const num = Number(value);
  return Number.isFinite(num) ? num : NaN;
};

const Badge = ({ fee }) => {
  if (fee.balance <= 0) return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200">✓ Paid</span>;
  if (fee.paid > 0)     return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 ring-1 ring-amber-200">◑ Partial</span>;
  return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-red-50 text-red-600 ring-1 ring-red-200">✕ Unpaid</span>;
};

const Modal = ({ children, onClose }) => (
  <div className="fixed inset-0 bg-black/50 backdrop-blur-sm flex items-center justify-center z-50 p-4" onClick={onClose}>
    <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm" onClick={(e) => e.stopPropagation()}>
      {children}
    </div>
  </div>
);

const Btn = ({ children, onClick, disabled, variant = "primary", size = "md", className = "" }) => {
  const base = "inline-flex items-center justify-center font-medium rounded-lg transition-all duration-150 disabled:opacity-40 disabled:cursor-not-allowed";
  const sizes = { sm: "px-2.5 py-1 text-xs", md: "px-4 py-2 text-sm", lg: "px-5 py-2.5 text-sm" };
  const variants = {
    primary: "bg-blue-600 hover:bg-blue-700 active:bg-blue-800 text-white shadow-sm",
    success: "bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm",
    warning: "bg-amber-500 hover:bg-amber-600 text-white shadow-sm",
    danger:  "bg-white hover:bg-red-600 text-red-600 hover:text-white ring-1 ring-red-200 hover:ring-red-600",
    ghost:   "bg-slate-100 hover:bg-slate-200 text-slate-700",
    outline: "bg-white hover:bg-slate-50 text-slate-700 ring-1 ring-slate-200",
  };
  return (
    <button onClick={onClick} disabled={disabled} className={`${base} ${sizes[size]} ${variants[variant]} ${className}`}>
      {children}
    </button>
  );
};

const StatCard = ({ label, value, sub, color = "text-slate-800", bg = "bg-white" }) => (
  <div className={`${bg} rounded-xl border border-slate-200 p-4 shadow-sm`}>
    <div className={`text-2xl font-bold tracking-tight ${color}`}>{value}</div>
    {sub && <div className="text-xs text-slate-400 mt-0.5">{sub}</div>}
    <div className="text-xs font-medium text-slate-500 mt-1">{label}</div>
  </div>
);

const FeeFormFields = ({ values, onChange, showArrears = false }) => {
  const total = FEE_ITEMS.reduce((sum, i) => sum + (parseFloat(values[i.key]) || 0), 0)
              + (showArrears ? parseFloat(values.arrears || 0) || 0 : 0);
  const inputCls = "w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-400 focus:border-transparent";
  const [tuition, ...others] = FEE_ITEMS;
  return (
    <div className="space-y-3">
      <div>
        <label className="text-xs font-medium text-slate-600 block mb-1">{tuition.label} (GHS) <span className="text-red-500">*</span></label>
        <input type="number" min="0" step="0.01" placeholder="0.00" value={values[tuition.key]}
          onChange={(e) => onChange(tuition.key, e.target.value)} className={inputCls} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        {others.map((item) => (
          <div key={item.key}>
            <label className="text-xs font-medium text-slate-600 block mb-1">{item.label} (GHS)</label>
            <input type="number" min="0" step="0.01" placeholder="0.00" value={values[item.key]}
              onChange={(e) => onChange(item.key, e.target.value)} className={inputCls} />
            {item.hint && <p className="text-[11px] text-slate-400 mt-0.5">{item.hint}</p>}
          </div>
        ))}
      </div>
      {showArrears ? (
        <div>
          <label className="text-xs font-medium text-slate-600 block mb-1">Arrears (GHS)</label>
          <input type="number" min="0" step="0.01" placeholder="Auto: unpaid balance from previous term" value={values.arrears}
            onChange={(e) => onChange("arrears", e.target.value)} className={inputCls} />
          <p className="text-[11px] text-slate-400 mt-0.5">Leave blank to carry forward the previous term's balance.</p>
        </div>
      ) : (
        <p className="text-xs text-slate-500 bg-slate-50 border border-slate-100 rounded-lg p-2.5">
          Arrears are carried forward automatically from each student's unpaid balance in the previous term.
        </p>
      )}
      <div className="flex items-center justify-between p-3 bg-blue-50 rounded-lg border border-blue-100">
        <span className="text-sm text-blue-700 font-medium">{showArrears ? "Total Due (before arrears if blank)" : "Charges per student"}</span>
        <span className="text-base font-bold text-blue-700">GHS {total.toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
      </div>
    </div>
  );
};

// ── Printable receipt helpers ───────────────────────────────────────────
// Builds one receipt "card" (used twice per sheet — office copy + parent copy).
const receiptCardHTML = (txn, copyLabel) => {
  const amount  = Number(txn.amount || 0).toLocaleString(undefined, { minimumFractionDigits: 2 });
  const balance = Number(txn.balance ?? 0);
  const isFull  = txn.is_full_payment !== undefined ? txn.is_full_payment : balance <= 0;
  const term    = TERMS.find((t) => t.value === txn.term)?.label || txn.term || "";
  return `
    <div class="receipt-card">
      <div class="copy-tag">${copyLabel}</div>
      <div class="r-header">
        ${SCHOOL_INFO.logoUrl ? `<img class="r-logo" src="${SCHOOL_INFO.logoUrl}" alt="" />` : ""}
        <div class="r-school">${SCHOOL_INFO.name}</div>
        ${SCHOOL_INFO.tagline ? `<div class="r-tagline">${SCHOOL_INFO.tagline}</div>` : ""}
        <div class="r-sub">${SCHOOL_INFO.address} · ${SCHOOL_INFO.email}</div>
      </div>
      <div class="r-title">PAYMENT RECEIPT</div>
      <div class="r-row"><span>Receipt No.</span><b>RCP-${String(txn.id).padStart(6, "0")}</b></div>
      <div class="r-row"><span>Date</span><b>${txn.date || ""}${txn.time ? "  " + txn.time : ""}</b></div>
      <div class="r-row"><span>Student</span><b>${txn.student_name || ""}</b></div>
      <div class="r-row"><span>Admission No.</span><b>${txn.admission_number || ""}</b></div>
      ${txn.school_class_name ? `<div class="r-row"><span>Class</span><b>${txn.school_class_name}</b></div>` : ""}
      ${(term || txn.year) ? `<div class="r-row"><span>Term / Year</span><b>${term}${txn.year ? " " + txn.year : ""}</b></div>` : ""}
      ${txn.note ? `<div class="r-row"><span>Note</span><b>${txn.note}</b></div>` : ""}
      ${txn.total_amount ? `<div class="r-row"><span>Total Fee Due</span><b>GHS ${Number(txn.total_amount).toLocaleString(undefined, { minimumFractionDigits: 2 })}</b></div>` : ""}
      <div class="r-amount"><span>Amount Paid</span><b>GHS ${amount}</b></div>
      <div class="r-balance ${isFull ? "r-balance-clear" : "r-balance-due"}">
        <span>${isFull ? "Balance" : "Balance Remaining"}</span>
        <b>GHS ${Math.max(balance, 0).toLocaleString(undefined, { minimumFractionDigits: 2 })}</b>
      </div>
      <div class="r-row"><span>Recorded By</span><b>${txn.recorded_by || ""}</b></div>
      <div class="r-stamp ${isFull ? "r-stamp-full" : "r-stamp-partial"}">
        ${isFull ? "✓ FULL PAYMENT" : "◑ PARTIAL PAYMENT"}
      </div>
      <div class="r-sign">
        <div class="r-sign-line">Headmaster's Signature</div>
      </div>
      <div class="r-footer">This is an official receipt. Please retain for your records.<br />Thank you for your payment. — Bethel Star Academy</div>
    </div>`;
};

// Wraps two copies of each transaction's receipt, one per A4 page, with a cut line.
const buildReceiptsDocument = (txns) => {
  const pages = txns.map((txn) => `
    <section class="sheet">
      ${receiptCardHTML(txn, "OFFICE COPY")}
      <div class="cut-line">✂ - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - CUT HERE - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - ✂</div>
      ${receiptCardHTML(txn, "PARENT COPY")}
    </section>`).join("");

  return `<!doctype html>
  <html>
  <head>
    <meta charset="utf-8" />
    <title>Receipts</title>
    <style>
      @page { size: A4; margin: 8mm 10mm; }
      * { box-sizing: border-box; }
      html, body { height: 100%; }
      body { font-family: Arial, Helvetica, sans-serif; color: #1e293b; margin: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }

      /* One A4 page per transaction: two copies stacked with room to spare. */
      .sheet {
        width: 100%; height: calc(297mm - 16mm);
        display: flex; flex-direction: column; justify-content: center; gap: 6mm;
        page-break-after: always; overflow: hidden;
      }
      .sheet:last-child { page-break-after: auto; }
      .receipt-card { border: 1.5px dashed #94a3b8; border-radius: 8px; padding: 10px 14px; position: relative; }
      .copy-tag { position: absolute; top: 7px; right: 12px; font-size: 9px; font-weight: 700; letter-spacing: 0.05em; color: #64748b; background: #f1f5f9; padding: 2px 7px; border-radius: 999px; }

      /* Centred header — logo stacked above the school name */
      .r-header {
        display: flex; flex-direction: column; align-items: center; text-align: center;
        background: #dbeafe; border: 1px solid #1e40af; border-radius: 8px;
        padding: 10px 12px 9px; margin-bottom: 8px;
        -webkit-print-color-adjust: exact; print-color-adjust: exact;
      }
      .r-logo {
        width: 56px; height: 56px; object-fit: contain;
        background: #fff; border: 2px solid #1e40af; border-radius: 50%;
        padding: 4px; margin-bottom: 6px;
      }
      .r-school { font-size: 16px; font-weight: 800; letter-spacing: 0.04em; line-height: 1.15; color: #1e40af; }
      .r-tagline {
        font-size: 7.5px; color: #1e40af; letter-spacing: 0.18em; margin-top: 4px;
        padding-top: 4px; border-top: 1px solid rgba(30,64,175,0.25); display: inline-block;
      }
      .r-sub { font-size: 9px; color: #475569; margin-top: 3px; }

      .r-title { font-size: 11px; font-weight: 700; letter-spacing: 0.16em; margin: 0 0 6px; padding: 5px 0 4px; border-top: 1px solid #bfdbfe; border-bottom: 1px solid #bfdbfe; color: #111827; text-align: center; }
      .r-row { display: flex; justify-content: space-between; font-size: 10.5px; padding: 2px 0; border-bottom: 1px dotted #e2e8f0; }
      .r-row span { color: #64748b; }
      .r-amount { display: flex; justify-content: space-between; align-items: center; font-size: 13px; margin: 6px 0 0 0; padding: 6px 9px; background: #eff6ff; border-radius: 6px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      .r-amount span { color: #1d4ed8; font-weight: 600; font-size: 11px; }
      .r-amount b { color: #1d4ed8; font-size: 14px; }
      .r-balance { display: flex; justify-content: space-between; align-items: center; font-size: 12px; margin: 5px 0 6px 0; padding: 5px 9px; border-radius: 6px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      .r-balance span { font-weight: 600; font-size: 10px; }
      .r-balance b { font-size: 12px; }
      .r-balance-clear { background: #f0fdf4; }
      .r-balance-clear span, .r-balance-clear b { color: #16a34a; }
      .r-balance-due { background: #fef2f2; }
      .r-balance-due span, .r-balance-due b { color: #dc2626; }
      .r-stamp { text-align: center; font-size: 10.5px; font-weight: 700; letter-spacing: 0.06em; border-radius: 6px; padding: 4px; margin-top: 6px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      .r-stamp-full { color: #16a34a; background: #f0fdf4; border: 1.5px solid #16a34a; }
      .r-stamp-partial { color: #d97706; background: #fffbeb; border: 1.5px solid #d97706; }
      .r-sign { display: flex; justify-content: flex-end; margin-top: 12px; }
      .r-sign-line { font-size: 9px; color: #374151; border-top: 1px solid #94a3b8; padding-top: 3px; width: 46%; text-align: center; }
      .r-footer { border-top: 1px solid #e5e7eb; color: #9ca3af; font-size: 8px; line-height: 1.4; margin-top: 10px; padding-top: 4px; text-align: center; }
      .cut-line { text-align: center; font-size: 9px; color: #94a3b8; margin: 0; letter-spacing: -0.5px; flex-shrink: 0; }
      @media print { .sheet { page-break-after: always; } }
    </style>
  </head>
  <body>
    ${pages}
    <script>
      window.onload = function () { window.print(); };
    </script>
  </body>
  </html>`;
};

const openPrintWindow = (txns) => {
  if (!txns.length) return;
  const win = window.open("", "_blank", "width=900,height=1000");
  if (!win) return; // popup blocked
  win.document.open();
  win.document.write(buildReceiptsDocument(txns));
  win.document.close();
};

const Fees = () => {
  const [tab, setTab]                       = useState("Fee Records");
  const [classes, setClasses]               = useState([]);
  const [students, setStudents]             = useState([]);
  const [selectedClass, setSelectedClass]   = useState("");
  const [selectedTerm, setSelectedTerm]     = useState("term1");
  const [selectedYear, setSelectedYear]     = useState(String(YEARS[0]));
  const [statusFilter, setStatusFilter]     = useState("");
  const [summary, setSummary]               = useState(null);
  const [loading, setLoading]               = useState(false);
  const [error, setError]                   = useState("");
  const [success, setSuccess]               = useState("");
  const [deletingFee, setDeletingFee]       = useState(null);

  // Pay
  const [payingFee, setPayingFee]   = useState(null);
  const [payAmount, setPayAmount]   = useState("");
  const [payNote, setPayNote]       = useState("");
  const [paying, setPaying]         = useState(false);
  const [downloadingReceipt, setDownloadingReceipt] = useState(false);

  // Arrears
  const [arrearsFee, setArrearsFee]       = useState(null);
  const [arrearsAmount, setArrearsAmount] = useState("");
  const [savingArrears, setSavingArrears] = useState(false);

  // Discounts
  const [discountFee, setDiscountFee] = useState(null);
  const [discountPercentage, setDiscountPercentage] = useState("");
  const [discountReason, setDiscountReason] = useState("");
  const [savingDiscount, setSavingDiscount] = useState(false);

  // Bill preview
  const [billFee, setBillFee] = useState(null);

  // History
  const [historyFee, setHistoryFee]         = useState(null);
  const [transactions, setTransactions]     = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  // Assign
  const [classAssign, setClassAssign]           = useState(makeEmptyAssign());
  const [assigning, setAssigning]               = useState(false);
  const [selectedStudent, setSelectedStudent]   = useState("");
  const [studentAssign, setStudentAssign]       = useState(makeEmptyAssign());
  const [assigningStudent, setAssigningStudent] = useState(false);

  // Receipts by date
  const [receiptDate, setReceiptDate]         = useState(todayISO());
  const [dayTransactions, setDayTransactions] = useState([]);
  const [loadingDayTxns, setLoadingDayTxns]   = useState(false);
  const [dayTxnsLoaded, setDayTxnsLoaded]     = useState(false);
  const [printingTxnId, setPrintingTxnId]     = useState(null);

  useEffect(() => { fetchClasses(); }, []);
  useEffect(() => { if (selectedClass) fetchStudents(selectedClass); else setStudents([]); }, [selectedClass]);
  useEffect(() => { if (selectedClass && selectedTerm) fetchSummary(); else setSummary(null); }, [selectedClass, selectedTerm, selectedYear, statusFilter]);
  useEffect(() => { setError(""); setSuccess(""); }, [tab, selectedClass, selectedTerm, selectedYear]);
  useEffect(() => { if (tab === "Receipts") fetchDayTransactions(); }, [tab, receiptDate]);

  const fetchClasses  = async () => { try { const r = await API.get("/classes/"); setClasses(r.data.results || r.data); } catch { setError("Failed to load classes."); } };
  const fetchStudents = async (id) => { try { const r = await API.get(`/students/?school_class=${id}`); setStudents(r.data.results || r.data); } catch { setError("Failed to load students."); } };

  const fetchSummary = async () => {
    setLoading(true); setError("");
    try {
      const r = await API.get(`/fees/summary/?school_class=${selectedClass}&term=${selectedTerm}&year=${selectedYear}` + (statusFilter ? `&status=${statusFilter}` : ""));
      setSummary(r.data);
    } catch { setError("Failed to load fee records."); }
    finally { setLoading(false); }
  };

  const openHistory = async (fee) => {
    setHistoryFee(fee); setTransactions([]); setLoadingHistory(true);
    try { const r = await API.get(`/fees/${fee.id}/transactions/`); setTransactions(r.data.transactions || []); }
    catch { setTransactions([]); }
    finally { setLoadingHistory(false); }
  };

  const fetchDayTransactions = async () => {
    if (!receiptDate) return;
    setLoadingDayTxns(true); setError(""); setDayTxnsLoaded(false);
    try {
      const r = await API.get(`/fees/transactions/?date=${receiptDate}`);
      setDayTransactions(r.data.results || r.data || []);
    } catch {
      setDayTransactions([]);
      setError("Failed to load receipts for this date.");
    } finally {
      setLoadingDayTxns(false); setDayTxnsLoaded(true);
    }
  };

  const printSingleReceipt = (txn) => {
    setPrintingTxnId(txn.id);
    try { openPrintWindow([txn]); }
    finally { setPrintingTxnId(null); }
  };

  const printAllForDay = () => {
    if (!dayTransactions.length) return;
    openPrintWindow(dayTransactions);
  };

  const downloadFile = async (url, fallbackFilename) => {
    const r = await API.get(url, { responseType: "blob" });

    // Extract filename from Content-Disposition header
    const disposition = r.headers["content-disposition"];
    let filename = fallbackFilename;
    if (disposition) {
      const match = disposition.match(/filename\*=UTF-8''(.+)|filename="?([^"]+)"?/);
      if (match) filename = decodeURIComponent(match[1] || match[2]);
    }

    const link = document.createElement("a");
    link.href = window.URL.createObjectURL(new Blob([r.data]));
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const downloadBill = async (url, filename) => {
    try { await downloadFile(url, filename); }
    catch { setError("Bill could not be generated."); }
  };

  const handleDeleteFee = async (fee) => {
    if (!window.confirm(`Delete fee record for ${fee.student_name}? This cannot be undone.`)) return;
    setDeletingFee(fee.id); setError("");
    try { await API.delete(`/fees/${fee.id}/`); setSuccess(`Deleted fee record for ${fee.student_name}.`); fetchSummary(); }
    catch { setError("Failed to delete fee record."); }
    finally { setDeletingFee(null); }
  };

  const submitPayment = async () => {
    const amount = asNumber(payAmount);
    const balance = asNumber(payingFee?.balance ?? 0);
    if (!payAmount || Number.isNaN(amount) || amount <= 0 || amount > balance) {
      setError("Enter a payment amount greater than 0 and no more than the outstanding balance.");
      return;
    }
    setPaying(true); setError("");
    try {
      const res = await API.post(`/fees/${payingFee.id}/pay/`, { amount: payAmount, note: payNote });
      const txnId       = res.data.transaction_id;
      const studentName = payingFee.student_name;
      const admNo       = payingFee.admission_number;

      setPayingFee(null); setPayAmount(""); setPayNote("");
      fetchSummary();
      setSuccess(`Payment of GHS ${payAmount} recorded for ${studentName}. Downloading receipt…`);

      // Auto-download receipt
      setDownloadingReceipt(true);
      try {
        await downloadFile(
          `/fees/receipt/${txnId}/`,
          `receipt_${admNo}_${selectedTerm}_${txnId}.pdf`,
        );
        setSuccess(`Payment recorded for ${studentName}. Receipt downloaded.`);
      } catch {
        setSuccess(`Payment recorded for ${studentName}. Receipt download failed — use History to retry.`);
      } finally {
        setDownloadingReceipt(false);
      }
    } catch (err) {
      setError(err.response?.data?.error || "Failed to record payment.");
    } finally {
      setPaying(false);
    }
  };

  // Download receipt from history
  const downloadReceiptFromHistory = async (txn, admNo) => {
    try {
      await downloadFile(
        `/fees/receipt/${txn.id}/`,
        `receipt_${admNo}_${txn.id}.pdf`,
      );
    } catch { setError("Receipt download failed."); }
  };

  const submitArrears = async () => {
    if (arrearsAmount === "" || parseFloat(arrearsAmount) < 0) { setError("Enter a valid arrears amount."); return; }
    setSavingArrears(true); setError("");
    try {
      await API.post(`/fees/${arrearsFee.id}/add-arrears/`, { arrears: arrearsAmount });
      setSuccess(`Arrears updated for ${arrearsFee.student_name}.`);
      setArrearsFee(null); setArrearsAmount(""); fetchSummary();
    } catch (err) { setError(err.response?.data?.error || "Failed to update arrears."); }
    finally { setSavingArrears(false); }
  };

  const submitDiscount = async () => {
    if (!discountPercentage || Number(discountPercentage) <= 0 || Number(discountPercentage) > 100) {
      setError("Enter a discount percentage greater than 0 and no more than 100.");
      return;
    }
    if (!discountReason.trim()) { setError("Enter a reason for the discount."); return; }
    setSavingDiscount(true); setError("");
    try {
      await API.post(`/fees/${discountFee.id}/discount/`, {
        percentage: discountPercentage,
        reason: discountReason,
      });
      setSuccess(`Discount applied for ${discountFee.student_name}.`);
      setDiscountFee(null);
      setDiscountPercentage("");
      setDiscountReason("");
      fetchSummary();
    } catch (err) {
      setError(err.response?.data?.error || "Failed to apply discount.");
    } finally { setSavingDiscount(false); }
  };

  const discountPreview = discountFee
    ? Math.round(grossOf(discountFee) * Number(discountPercentage || 0)) / 100
    : 0;
  const discountCredit = discountFee
    ? Math.max(0, discountPreview - Number(discountFee.balance))
    : 0;

  const submitClassAssign = async () => {
    if (!selectedClass || !selectedTerm || invalidItem(classAssign)) {
      setError("Please select a class and term, and enter a Tuition Fee greater than zero. Other amounts must be zero or more.");
      return;
    }
    setAssigning(true); setError("");
    try {
      const res = await API.post("/fees/bulk-assign/", {
        school_class: selectedClass,
        term: selectedTerm,
        year: selectedYear,
        ...itemsPayload(classAssign),
      });
      setSuccess(`Done — ${res.data.created} created, ${res.data.updated} updated. Arrears were carried forward from the previous term.`);
      setClassAssign(makeEmptyAssign()); fetchSummary();
      await downloadBill(`/fees/bill/class/?school_class=${selectedClass}&term=${selectedTerm}&year=${selectedYear}`, `class_bill_${selectedTerm}_${selectedYear}.pdf`);
    } catch (err) { setError(err.response?.data?.error || "Failed to assign fees."); }
    finally { setAssigning(false); }
  };

  const submitStudentAssign = async () => {
    const arrears = studentAssign.arrears === "" ? null : asNumber(studentAssign.arrears);
    if (!selectedStudent || !selectedTerm || invalidItem(studentAssign) || (arrears !== null && (Number.isNaN(arrears) || arrears < 0))) {
      setError("Please select a student and term, and enter a Tuition Fee greater than zero. Other amounts must be zero or more.");
      return;
    }
    setAssigningStudent(true); setError("");
    try {
      await API.post("/fees/assign-student/", {
        student: selectedStudent, term: selectedTerm, year: selectedYear,
        ...itemsPayload(studentAssign),
        arrears: studentAssign.arrears,
      });
      setSuccess("Fee assigned successfully.");
      const cap = selectedStudent;
      setStudentAssign(makeEmptyAssign()); setSelectedStudent(""); fetchSummary();
      await downloadBill(`/fees/bill/student/${cap}/?term=${selectedTerm}&year=${selectedYear}`, `bill_${cap}_${selectedTerm}_${selectedYear}.pdf`);
    } catch (err) { setError(err.response?.data?.error || "Failed to assign fee."); }
    finally { setAssigningStudent(false); }
  };

  const carryForwardArrears = async () => {
    if (!selectedClass) return;
    const termLabel = TERMS.find((t) => t.value === selectedTerm)?.label;
    if (!window.confirm(`Reset every student's arrears for ${termLabel} ${selectedYear} to their unpaid balance from the previous term? Arrears typed in by hand will be replaced.`)) return;
    setError("");
    try {
      const res = await API.post("/fees/carry-forward-arrears/", { school_class: selectedClass, term: selectedTerm, year: selectedYear });
      setSuccess(`Arrears carried forward: ${res.data.updated} updated, ${res.data.unchanged} unchanged.`);
      fetchSummary();
    } catch (err) { setError(err.response?.data?.error || "Failed to carry forward arrears."); }
  };

  const printAllClassBills = () => {
    const records = summary?.records || [];
    if (!records.length) return;
    const termLabel = TERMS.find((t) => t.value === selectedTerm)?.label || selectedTerm;
    const ok = printAllBills(records, SCHOOL_INFO, termLabel);
    if (!ok) setError("Pop-up blocked. Please allow pop-ups for this site and try again.");
  };

  const filteredRecords = (summary?.records || []).filter((fee) => {
    if (!statusFilter) return true;
    if (statusFilter === "paid")    return fee.balance <= 0;
    if (statusFilter === "partial") return fee.paid > 0 && fee.balance > 0;
    if (statusFilter === "unpaid")  return Number(fee.paid) === 0;
    return true;
  });

  const SelectField = ({ label, value, onChange, children, disabled }) => (
    <div>
      {label && <label className="text-xs font-medium text-slate-600 block mb-1">{label}</label>}
      <select value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}
        className="border border-slate-200 p-2.5 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-400 focus:border-transparent disabled:opacity-50 disabled:bg-slate-50 w-full">
        {children}
      </select>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50">
      {downloadingReceipt && (
        <div className="fixed top-4 right-4 z-50 bg-blue-600 text-white text-sm px-4 py-2.5 rounded-xl shadow-lg flex items-center gap-2">
          <span className="animate-spin">⟳</span> Generating receipt…
        </div>
      )}

      <div className="max-w-7xl mx-auto p-6">
        <div className="mb-6">
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">Fee Management</h1>
          <p className="text-sm text-slate-500 mt-0.5">Manage student fees, payments and billing</p>
        </div>

        {error   && (
          <div className="mb-4 flex items-start gap-3 p-4 bg-red-50 border border-red-200 text-red-700 rounded-xl text-sm">
            <span>⚠</span> {error}
            <button onClick={() => setError("")} className="ml-auto text-red-400 hover:text-red-600">✕</button>
          </div>
        )}
        {success && (
          <div className="mb-4 flex items-start gap-3 p-4 bg-emerald-50 border border-emerald-200 text-emerald-700 rounded-xl text-sm">
            <span>✓</span> {success}
            <button onClick={() => setSuccess("")} className="ml-auto text-emerald-400 hover:text-emerald-600">✕</button>
          </div>
        )}

        {/* Filter bar */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 mb-5">
          {tab === "Receipts" ? (
            <div className="flex flex-wrap gap-3 items-end">
              <div>
                <label className="text-xs font-medium text-slate-600 block mb-1">Date</label>
                <input type="date" value={receiptDate} max={todayISO()}
                  onChange={(e) => setReceiptDate(e.target.value)}
                  className="border border-slate-200 p-2.5 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-400 focus:border-transparent" />
              </div>
              <Btn variant="outline" onClick={fetchDayTransactions} disabled={loadingDayTxns}>
                {loadingDayTxns ? "Loading…" : "Refresh"}
              </Btn>
              <Btn variant="primary" onClick={printAllForDay} disabled={!dayTransactions.length}>
                🖨️ Print All Receipts for This Day
              </Btn>
              {dayTxnsLoaded && (
                <span className="text-xs text-slate-400 ml-1">
                  {dayTransactions.length} receipt{dayTransactions.length === 1 ? "" : "s"} found
                </span>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap gap-3 items-end">
              <div className="min-w-[160px]">
                <SelectField value={selectedClass} onChange={setSelectedClass}>
                  <option value="">Select Class</option>
                  {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </SelectField>
              </div>
              <SelectField value={selectedTerm} onChange={setSelectedTerm}>
                {TERMS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </SelectField>
              <SelectField value={selectedYear} onChange={setSelectedYear}>
                {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
              </SelectField>
              {tab === "Fee Records" && (
                <SelectField value={statusFilter} onChange={setStatusFilter}>
                  {STATUS_FILTERS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                </SelectField>
              )}
            </div>
          )}
        </div>

        {/* Tabs */}
        <div className="flex gap-1 bg-slate-100 p-1 rounded-xl mb-6 w-fit">
          {TABS.map((t) => (
            <button key={t} onClick={() => setTab(t)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-all duration-150 ${tab === t ? "bg-white text-blue-600 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
              {t}
            </button>
          ))}
        </div>

        {/* ── Fee Records ── */}
        {tab === "Fee Records" && (
          <>
            {!selectedClass && (
              <div className="text-center py-20 text-slate-400">
                <div className="text-5xl mb-3">💳</div>
                <p className="font-medium">Select a class to view fee records</p>
              </div>
            )}
            {loading && (
              <div className="text-center py-16 text-slate-400">
                <div className="animate-spin text-3xl mb-2">⟳</div>
                <p className="text-sm">Loading records...</p>
              </div>
            )}
            {summary && !loading && (
              <>
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
                  <StatCard label="Total Expected"  value={`GHS ${Number(summary.total_expected).toLocaleString()}`} color="text-slate-800" />
                  <StatCard label="Total Collected" value={`GHS ${Number(summary.total_paid).toLocaleString()}`}     color="text-emerald-600" bg="bg-emerald-50" />
                  <StatCard label="Outstanding"     value={`GHS ${Number(summary.total_balance).toLocaleString()}`}  color="text-red-600"     bg="bg-red-50" />
                  <StatCard label="Fully Paid"      value={`${summary.fully_paid} / ${summary.total_students}`}
                    sub={`${summary.partial} partial · ${summary.unpaid} unpaid`} color="text-blue-600" bg="bg-blue-50" />
                </div>

                <div className="flex justify-end gap-2 mb-3">
                  <Btn
                    variant="primary"
                    size="sm"
                    onClick={printAllClassBills}
                    disabled={!summary?.records?.length}
                  >
                    🖨️ Print All Bills ({summary?.records?.length || 0})
                  </Btn>
                  <Btn variant="outline" size="sm" onClick={carryForwardArrears}>↻ Carry forward arrears from previous term</Btn>
                </div>

                {filteredRecords.length > 0 ? (
                  <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="bg-slate-50 border-b border-slate-200">
                            {["Student","Tuition","Other Fees","Arrears","Discount","Total","Paid","Balance","Status","Actions"].map((h) => (
                              <th key={h} className={`p-3 text-xs font-semibold text-slate-500 uppercase tracking-wide ${h === "Student" || h === "Actions" ? "text-left" : "text-right"} ${h === "Status" || h === "Actions" ? "text-center" : ""}`}>{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {filteredRecords.map((fee) => (
                            <tr key={fee.id} className="hover:bg-slate-50 transition-colors">
                              <td className="p-3">
                                <div className="font-medium text-slate-800">{fee.student_name}</div>
                                <div className="text-xs text-slate-400">{fee.admission_number}</div>
                              </td>
                              <td className="p-3 text-right text-slate-600">{Number(fee.amount).toLocaleString()}</td>
                              <td className="p-3 text-right text-slate-600" title={FEE_ITEMS.slice(1).map((i) => `${i.label}: ${Number(fee[i.key] || 0).toLocaleString()}`).join("\n")}>{otherFeesOf(fee).toLocaleString()}</td>
                              <td className="p-3 text-right text-red-500">{Number(fee.arrears).toLocaleString()}</td>
                              <td className="p-3 text-right text-indigo-600">{Number(fee.discount || 0) > 0 ? `−${Number(fee.discount).toLocaleString()}` : "—"}</td>
                              <td className="p-3 text-right font-semibold text-slate-800">{Number(fee.total_amount).toLocaleString()}</td>
                              <td className="p-3 text-right font-medium text-emerald-600">{Number(fee.paid).toLocaleString()}</td>
                              <td className={`p-3 text-right font-medium ${Number(fee.balance) < 0 ? "text-emerald-600" : "text-red-500"}`}>
                                {Number(fee.balance) < 0
                                  ? `Credit ${Number(fee.credit_balance ?? -Number(fee.balance)).toLocaleString()}`
                                  : Number(fee.balance).toLocaleString()}
                              </td>
                              <td className="p-3 text-center"><Badge fee={fee} /></td>
                              <td className="p-3">
                                <div className="flex gap-1.5 justify-center flex-wrap">
                                  {fee.balance > 0 && (
                                    <Btn size="sm" variant="primary" onClick={() => { setPayingFee(fee); setPayAmount(""); setPayNote(""); setError(""); setSuccess(""); }}>Pay</Btn>
                                  )}
                                  {Number(fee.paid) > 0 && (
                                    <Btn size="sm" variant="success" onClick={() => openHistory(fee)}>History</Btn>
                                  )}
                                  <Btn size="sm" variant="warning" onClick={() => { setArrearsFee(fee); setArrearsAmount(fee.arrears); setError(""); setSuccess(""); }}>Arrears</Btn>
                                  {fee.balance > 0 && (
                                    <Btn size="sm" variant="ghost" onClick={() => { setDiscountFee(fee); setDiscountPercentage(""); setDiscountReason(""); setError(""); setSuccess(""); }}>Discount</Btn>
                                  )}
                                  <Btn size="sm" variant="ghost" onClick={() => setBillFee(fee)}>Bill</Btn>
                                  <Btn size="sm" variant="danger" disabled={deletingFee === fee.id} onClick={() => handleDeleteFee(fee)}>
                                    {deletingFee === fee.id ? "…" : "Delete"}
                                  </Btn>
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : (
                  <div className="text-center py-16 text-slate-400">
                    <div className="text-4xl mb-2">📭</div>
                    <p>No fee records found for this filter.</p>
                  </div>
                )}
              </>
            )}
          </>
        )}

        {/* ── Assign to Class ── */}
        {tab === "Assign to Class" && (
          <div className="max-w-lg">
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6">
              <h2 className="font-semibold text-slate-800 mb-1">Assign to Entire Class</h2>
              <p className="text-sm text-slate-500 mb-5">Sets the same fee structure for every student in the selected class.</p>
              <div className="space-y-4">
                <SelectField label="Class" value={selectedClass} onChange={setSelectedClass}>
                  <option value="">Select Class</option>
                  {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </SelectField>
                <div className="grid grid-cols-2 gap-3">
                  <SelectField label="Term" value={selectedTerm} onChange={setSelectedTerm}>
                    {TERMS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                  </SelectField>
                  <SelectField label="Year" value={selectedYear} onChange={setSelectedYear}>
                    {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
                  </SelectField>
                </div>
                <FeeFormFields values={classAssign} onChange={(f, v) => setClassAssign((p) => ({ ...p, [f]: v }))} />
                <Btn variant="primary" onClick={submitClassAssign} disabled={assigning} className="w-full justify-center py-2.5">
                  {assigning ? "Assigning…" : "Assign Fees to Entire Class"}
                </Btn>
              </div>
            </div>
          </div>
        )}

        {/* ── Assign to Student ── */}
        {tab === "Assign to Student" && (
          <div className="max-w-lg">
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6">
              <h2 className="font-semibold text-slate-800 mb-1">Assign to Student</h2>
              <p className="text-sm text-slate-500 mb-5">Assign or update fees for a specific student, including arrears.</p>
              <div className="space-y-4">
                <SelectField label="Class" value={selectedClass} onChange={setSelectedClass}>
                  <option value="">Select Class</option>
                  {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </SelectField>
                <SelectField label="Student" value={selectedStudent} onChange={setSelectedStudent} disabled={!students.length}>
                  <option value="">Select Student</option>
                  {students.map((s) => <option key={s.id} value={s.id}>{s.student_name || s.admission_number || "Unknown"}</option>)}
                </SelectField>
                <div className="grid grid-cols-2 gap-3">
                  <SelectField label="Term" value={selectedTerm} onChange={setSelectedTerm}>
                    {TERMS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                  </SelectField>
                  <SelectField label="Year" value={selectedYear} onChange={setSelectedYear}>
                    {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
                  </SelectField>
                </div>
                <FeeFormFields values={studentAssign} onChange={(f, v) => setStudentAssign((p) => ({ ...p, [f]: v }))} showArrears />
                <Btn variant="primary" onClick={submitStudentAssign} disabled={assigningStudent} className="w-full justify-center py-2.5">
                  {assigningStudent ? "Saving…" : "Assign Fee to Student"}
                </Btn>
              </div>
            </div>
          </div>
        )}

        {/* ── Receipts by Date ── */}
        {tab === "Receipts" && (
          <>
            {loadingDayTxns && (
              <div className="text-center py-16 text-slate-400">
                <div className="animate-spin text-3xl mb-2">⟳</div>
                <p className="text-sm">Loading receipts...</p>
              </div>
            )}
            {!loadingDayTxns && dayTxnsLoaded && dayTransactions.length === 0 && (
              <div className="text-center py-16 text-slate-400">
                <div className="text-4xl mb-2">🧾</div>
                <p>No payments were recorded on this date.</p>
              </div>
            )}
            {!loadingDayTxns && dayTransactions.length > 0 && (
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-slate-50 border-b border-slate-200">
                        {["Time","Student","Adm No.","Class","Amount","Note","Recorded By","Actions"].map((h) => (
                          <th key={h} className={`p-3 text-xs font-semibold text-slate-500 uppercase tracking-wide ${h === "Actions" ? "text-center" : h === "Amount" ? "text-right" : "text-left"}`}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {dayTransactions.map((txn) => (
                        <tr key={txn.id} className="hover:bg-slate-50 transition-colors">
                          <td className="p-3 text-slate-500">{txn.time}</td>
                          <td className="p-3 font-medium text-slate-800">{txn.student_name}</td>
                          <td className="p-3 text-slate-500">{txn.admission_number}</td>
                          <td className="p-3 text-slate-500">{txn.school_class_name || "—"}</td>
                          <td className="p-3 text-right font-semibold text-emerald-600">GHS {Number(txn.amount).toLocaleString()}</td>
                          <td className="p-3 text-slate-400 italic truncate max-w-[140px]">{txn.note || "—"}</td>
                          <td className="p-3 text-slate-500">{txn.recorded_by}</td>
                          <td className="p-3">
                            <div className="flex gap-1.5 justify-center flex-wrap">
                              <Btn size="sm" variant="primary" disabled={printingTxnId === txn.id} onClick={() => printSingleReceipt(txn)}>
                                🖨️ Print
                              </Btn>
                              <Btn size="sm" variant="ghost" onClick={() => downloadReceiptFromHistory(txn, txn.admission_number)}>PDF</Btn>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    {dayTransactions.length > 0 && (
                      <tfoot>
                        <tr className="bg-slate-50 border-t border-slate-200">
                          <td colSpan={4} className="p-3 text-xs font-semibold text-slate-500 uppercase">Total Collected</td>
                          <td className="p-3 text-right font-bold text-emerald-700">
                            GHS {dayTransactions.reduce((sum, t) => sum + Number(t.amount || 0), 0).toLocaleString()}
                          </td>
                          <td colSpan={3}></td>
                        </tr>
                      </tfoot>
                    )}
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* ── Bill preview ── */}
      {billFee && (
        <FeeBillModal
          fee={billFee}
          school={SCHOOL_INFO}
          termLabel={TERMS.find((t) => t.value === billFee.term)?.label || billFee.term}
          onClose={() => setBillFee(null)}
          onDownloadPdf={() => downloadBill(
            `/fees/bill/student/${billFee.student}/?term=${billFee.term}&year=${billFee.year}`,
            `bill_${billFee.admission_number}_${billFee.term}_${billFee.year}.pdf`,
          )}
        />
      )}

      {/* ── Pay modal ── */}
      {payingFee && (
        <Modal onClose={() => { setPayingFee(null); setPayAmount(""); setPayNote(""); }}>
          <div className="p-6">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-lg font-bold text-slate-800">Record Payment</h2>
                <p className="text-sm text-slate-500">{payingFee.student_name}</p>
              </div>
              <button onClick={() => { setPayingFee(null); setPayAmount(""); setPayNote(""); }} className="text-slate-400 hover:text-slate-600 text-xl">✕</button>
            </div>
            <div className="grid grid-cols-3 gap-2 mb-5">
              {[
                { label: "Total Due", value: `GHS ${Number(payingFee.total_amount).toLocaleString()}`, color: "text-slate-700" },
                { label: "Paid",      value: `GHS ${Number(payingFee.paid).toLocaleString()}`,         color: "text-emerald-600" },
                { label: "Balance",   value: `GHS ${Number(payingFee.balance).toLocaleString()}`,      color: "text-red-600" },
              ].map((s) => (
                <div key={s.label} className="bg-slate-50 rounded-lg p-2.5 text-center border border-slate-100">
                  <div className={`font-bold text-sm ${s.color}`}>{s.value}</div>
                  <div className="text-xs text-slate-400 mt-0.5">{s.label}</div>
                </div>
              ))}
            </div>
            <div className="space-y-3 mb-5">
              {error && <div className="bg-red-50 text-red-700 border border-red-100 rounded-lg px-3 py-2 text-xs">{error}</div>}
              <div>
                <label className="text-xs font-medium text-slate-600 block mb-1">Amount (GHS) <span className="text-red-500">*</span></label>
                <input type="number" min="0.01" step="0.01" max={payingFee.balance} value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)} placeholder={`Max: GHS ${payingFee.balance}`} autoFocus
                  className="w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-400" />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-600 block mb-1">Note <span className="text-slate-400">(optional)</span></label>
                <input type="text" value={payNote} onChange={(e) => setPayNote(e.target.value)}
                  placeholder="e.g. Cash, mobile money, bank transfer..."
                  className="w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-400" />
              </div>
            </div>
            <div className="bg-blue-50 border border-blue-100 rounded-lg px-3 py-2 mb-4 text-xs text-blue-600 flex items-center gap-2">
              🧾 A receipt PDF will be downloaded automatically after confirming.
            </div>
            <div className="flex gap-3">
              <Btn variant="primary" onClick={submitPayment} disabled={paying} className="flex-1 justify-center py-2.5">
                {paying ? "Saving…" : "Confirm & Download Receipt"}
              </Btn>
              <Btn variant="outline" onClick={() => { setPayingFee(null); setPayAmount(""); setPayNote(""); }} className="flex-1 justify-center py-2.5">
                Cancel
              </Btn>
            </div>
          </div>
        </Modal>
      )}

      {/* ── Arrears modal ── */}
      {arrearsFee && (
        <Modal onClose={() => { setArrearsFee(null); setArrearsAmount(""); }}>
          <div className="p-6">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-lg font-bold text-slate-800">Update Arrears</h2>
                <p className="text-sm text-slate-500">{arrearsFee.student_name}</p>
              </div>
              <button onClick={() => { setArrearsFee(null); setArrearsAmount(""); }} className="text-slate-400 hover:text-slate-600 text-xl">✕</button>
            </div>
            <div className="mb-5">
              <label className="text-xs font-medium text-slate-600 block mb-1">Arrears Amount (GHS)</label>
              <input type="number" min="0" step="0.01" value={arrearsAmount} onChange={(e) => setArrearsAmount(e.target.value)}
                placeholder="0.00" autoFocus
                className="w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-amber-400" />
            </div>
            <div className="flex gap-3">
              <Btn variant="warning" onClick={submitArrears} disabled={savingArrears} className="flex-1 justify-center py-2.5">
                {savingArrears ? "Saving…" : "Update Arrears"}
              </Btn>
              <Btn variant="outline" onClick={() => { setArrearsFee(null); setArrearsAmount(""); }} className="flex-1 justify-center py-2.5">Cancel</Btn>
            </div>
          </div>
        </Modal>
      )}

      {discountFee && (
        <Modal onClose={() => { setDiscountFee(null); setDiscountPercentage(""); setDiscountReason(""); }}>
          <div className="p-6">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-lg font-bold text-slate-800">Apply Discount</h2>
                <p className="text-sm text-slate-500">{discountFee.student_name} · Total fees GHS {grossOf(discountFee).toLocaleString()} · Balance GHS {Number(discountFee.balance).toLocaleString()}</p>
              </div>
              <button onClick={() => { setDiscountFee(null); setDiscountPercentage(""); setDiscountReason(""); }} className="text-slate-400 hover:text-slate-600 text-xl">✕</button>
            </div>
            <div className="space-y-3 mb-5">
              <div>
                <label className="text-xs font-medium text-slate-600 block mb-1">Discount percentage of total fees (max 100%)</label>
                <input type="number" min="0.01" max="100" step="0.01" value={discountPercentage}
                  onChange={(e) => setDiscountPercentage(e.target.value)}
                  placeholder="e.g. 10"
                  className="w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-400" />
                <p className="mt-1 text-xs text-indigo-700">
                  Estimated discount: GHS {discountPreview.toLocaleString(undefined, { minimumFractionDigits: 2 })}
                  {discountCredit > 0 && ` · GHS ${discountCredit.toLocaleString(undefined, { minimumFractionDigits: 2 })} credit for manual refund`}
                </p>
              </div>
              <div>
                <label className="text-xs font-medium text-slate-600 block mb-1">Reason <span className="text-red-500">*</span></label>
                <textarea value={discountReason} onChange={(e) => setDiscountReason(e.target.value)}
                  placeholder="e.g. Sibling discount" rows={3}
                  className="w-full border border-slate-200 p-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-indigo-400" />
              </div>
            </div>
            <div className="flex gap-3">
              <Btn variant="primary" onClick={submitDiscount} disabled={savingDiscount} className="flex-1 justify-center py-2.5">
                {savingDiscount ? "Applying…" : "Apply Discount"}
              </Btn>
              <Btn variant="outline" onClick={() => { setDiscountFee(null); setDiscountPercentage(""); setDiscountReason(""); }} className="flex-1 justify-center py-2.5">Cancel</Btn>
            </div>
          </div>
        </Modal>
      )}

      {/* ── Payment History modal ── */}
      {historyFee && (
        <Modal onClose={() => setHistoryFee(null)}>
          <div className="p-6 max-w-md w-full">
            <div className="flex items-start justify-between mb-4">
              <div>
                <h2 className="text-lg font-bold text-slate-800">Payment History</h2>
                <p className="text-sm text-slate-500">{historyFee.student_name}</p>
              </div>
              <button onClick={() => setHistoryFee(null)} className="text-slate-400 hover:text-slate-600 text-xl">✕</button>
            </div>
            <div className="grid grid-cols-3 gap-2 mb-5">
              {[
                { label: "Total Due", value: `GHS ${Number(historyFee.total_amount).toLocaleString()}`, color: "text-slate-700" },
                { label: "Paid",      value: `GHS ${Number(historyFee.paid).toLocaleString()}`,         color: "text-emerald-600" },
                { label: "Balance",   value: `GHS ${Number(historyFee.balance).toLocaleString()}`,      color: Number(historyFee.balance) > 0 ? "text-red-600" : "text-emerald-600" },
              ].map((s) => (
                <div key={s.label} className="bg-slate-50 rounded-lg p-2.5 text-center border border-slate-100">
                  <div className={`font-bold text-sm ${s.color}`}>{s.value}</div>
                  <div className="text-xs text-slate-400 mt-0.5">{s.label}</div>
                </div>
              ))}
            </div>

            {loadingHistory && <div className="text-center py-8 text-slate-400 text-sm">Loading transactions...</div>}

            {!loadingHistory && transactions.length === 0 && (
              <div className="text-center py-10 text-slate-400">
                <div className="text-3xl mb-2">🧾</div>
                <p className="text-sm">No payment records found.</p>
                <p className="text-xs mt-1 text-slate-300">Payments recorded going forward will appear here.</p>
              </div>
            )}

            {!loadingHistory && transactions.length > 0 && (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-0.5">
                {transactions.map((t) => (
                  <div key={t.id} className="flex items-start justify-between p-3 rounded-xl bg-slate-50 border border-slate-100 hover:border-slate-200 transition-colors">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full bg-emerald-400 flex-shrink-0"></span>
                        <span className="text-xs text-slate-500">{t.date}</span>
                        <span className="text-xs text-slate-300">·</span>
                        <span className="text-xs text-slate-400">{t.time}</span>
                      </div>
                      {t.note && <p className="text-xs text-slate-500 mt-1 italic truncate">"{t.note}"</p>}
                      <p className="text-xs text-slate-400 mt-0.5">by {t.recorded_by}</p>
                    </div>
                    <div className="ml-3 flex flex-col items-end gap-1.5 flex-shrink-0">
                      <span className="text-sm font-bold text-emerald-600">+ GHS {Number(t.amount).toLocaleString()}</span>
                      <button
                        onClick={() => downloadReceiptFromHistory(t, historyFee.admission_number)}
                        className="text-xs text-blue-500 hover:text-blue-700 underline underline-offset-2"
                      >
                        Receipt
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <Btn variant="outline" onClick={() => setHistoryFee(null)} className="w-full justify-center mt-4 py-2">Close</Btn>
          </div>
        </Modal>
      )}
    </div>
  );
};

export default Fees;