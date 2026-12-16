// Fee items billed each term. Keys match the backend Fee model fields.
// "amount" is stored in the existing column and is now called Tuition Fee.
export const FEE_ITEMS = [
  { key: "amount",          label: "Tuition Fee", required: true },
  { key: "pta_fee",         label: "P.T.A" },
  { key: "first_aid_fee",   label: "First Aid" },
  { key: "exams_fee",       label: "Exams Fee" },
  { key: "maintenance_fee", label: "Maintenance" },
  { key: "toiletries_fee",  label: "Toiletries" },
  { key: "report_fee",      label: "Report Fee" },
  { key: "graduation_fee",  label: "Graduation Fee", hint: "Only fill in the term it is charged" },
  { key: "disp_fee",        label: "DISP" },
  { key: "computer_fee",    label: "Computer Fee" },
];

// Older columns: no longer entered, but still counted on existing records.
export const LEGACY_ITEMS = [
  { key: "book_user_fee", label: "Book User Fee" },
  { key: "workbook_fee",  label: "Workbook Fee" },
];

export const ITEM_KEYS_EXTRA = FEE_ITEMS.filter((i) => i.key !== "amount").map((i) => i.key);

export const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

// Everything charged on a fee record before discount.
export const grossOf = (fee) =>
  [...FEE_ITEMS, ...LEGACY_ITEMS].reduce((sum, i) => sum + num(fee?.[i.key]), num(fee?.arrears));

// Every charge except tuition and arrears (new items + legacy).
export const otherFeesOf = (fee) =>
  [...FEE_ITEMS.filter((i) => i.key !== "amount"), ...LEGACY_ITEMS].reduce(
    (sum, i) => sum + num(fee?.[i.key]),
    0
  );

export const emptyAssign = () => ({
  ...Object.fromEntries(FEE_ITEMS.map((i) => [i.key, ""])),
  arrears: "",
});

// Body for the assign endpoints: every item as a number (blank = 0).
export const itemsPayload = (values) =>
  Object.fromEntries(FEE_ITEMS.map((i) => [i.key, values[i.key] === "" ? 0 : values[i.key]]));

export const invalidItem = (values) =>
  FEE_ITEMS.some((i) => {
    const v = values[i.key];
    if (v === "" || v == null) return i.required;
    const n = Number(v);
    return !Number.isFinite(n) || n < 0 || (i.required && n <= 0);
  });