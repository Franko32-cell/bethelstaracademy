export const SBA_COMPONENTS = [
  { key: "test1", label: "Test 1", max: 20 },
  { key: "group_work", label: "Group Work", max: 20 },
  { key: "test2", label: "Test 2", max: 20 },
  { key: "exam", label: "Exam", max: 100 },
];

// Kindergarten 1/2 enter two raw marks: SBA /100 and Exam /100 (SBA is stored in
// the existing `test1` field). Creche, Nursery 1 and Nursery 2 enter only an
// Exam mark /100.
export const KG_COMPONENTS = [
  { key: "test1", label: "SBA", max: 100 },
  { key: "exam", label: "Exam", max: 100 },
];

export const EXAM_ONLY_COMPONENTS = [{ key: "exam", label: "Exam", max: 100 }];

// All pre-school classes share the level "nursery_kg", so the class NAME decides
// the entry form. Mirrors effective_level() in the backend scoring.py.
const KG_NAME_RE = /kindergarten|\bkg/i;
const PRESCHOOL_NAME_RE = /nursery|cr[e\u00e8]che/i;

export const effectiveLevel = (level, className = "") => {
  const name = String(className || "").trim();
  if (String(level || "").toLowerCase() === "kg") return "kg"; // explicit Kindergarten level
  if (name) {
    if (KG_NAME_RE.test(name)) return "kg";
    if (PRESCHOOL_NAME_RE.test(name)) return "nursery_kg";
  }
  const raw = String(level || "basic_7_9").toLowerCase();
  if (raw === "kg") return "kg";
  if (["nursery_kg", "nursery", "creche"].includes(raw)) return "nursery_kg";
  return level || "basic_7_9";
};

export const isKgLevel = (level) => String(level || "").toLowerCase() === "kg";

export const isExamOnly = (level) =>
  ["nursery_kg", "nursery", "creche"].includes(String(level || "").toLowerCase());

export const isPreschoolLevel = (level) => isKgLevel(level) || isExamOnly(level);

// Maximum shown for the SBA and Exam columns: 100 for KG, 50 for everyone else.
export const scoreMax = (level) => (isKgLevel(level) ? 100 : 50);

// Which input boxes a results-entry form should show for a class.
export const componentsFor = (level) =>
  isKgLevel(level)
    ? KG_COMPONENTS
    : isExamOnly(level)
    ? EXAM_ONLY_COMPONENTS
    : SBA_COMPONENTS;

export const roundHalfUp = (value, digits = 1) => {
  const factor = 10 ** digits;
  return Math.floor(Number(value) * factor + 0.5 + Number.EPSILON) / factor;
};

export const scoreResult = (values = {}, level = "basic_7_9") => {
  const test1 = Number(values.test1) || 0;
  const groupWork = Number(values.group_work) || 0;
  const test2 = Number(values.test2) || 0;
  const exam = Number(values.exam) || 0;
  const sbaRaw = roundHalfUp(test1 + groupWork + test2);

  if (isExamOnly(level)) {
    const examScore = roundHalfUp(exam);
    return { examOnly: true, sbaRaw: 0, sba: 0, examScore, total: examScore };
  }

  if (isKgLevel(level)) {
    const sba = test1 ? roundHalfUp(test1) : 0;
    const examScore = roundHalfUp(exam);
    // Older KG records have only an exam mark: keep their total as the exam.
    const total = sba ? roundHalfUp((sba + examScore) / 2) : examScore;
    return { examOnly: false, sbaRaw: sba, sba, examScore, total };
  }

  const sba = roundHalfUp((sbaRaw / 60) * 50);
  const examScore = roundHalfUp((exam / 100) * 50);
  return {
    examOnly: false,
    sbaRaw,
    sba,
    examScore,
    total: roundHalfUp(sba + examScore),
  };
};

export const emptyResult = () => ({
  test1: "",
  group_work: "",
  test2: "",
  exam: "",
});