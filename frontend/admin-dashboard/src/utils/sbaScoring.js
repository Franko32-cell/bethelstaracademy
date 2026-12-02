export const SBA_COMPONENTS = [
  { key: "test1", label: "Test 1", max: 20 },
  { key: "group_work", label: "Group Work", max: 20 },
  { key: "test2", label: "Test 2", max: 20 },
  { key: "exam", label: "Exam", max: 100 },
];

export const isKgLevel = (level) =>
  ["nursery_kg", "nursery", "kg"].includes(String(level || "").toLowerCase());

// No class is exam-only any more: Nursery/KG also record SBA components
// (SBA /100 + Exam /100 = Total /100). Kept so existing imports keep working.
export const isExamOnly = () => false;

// Maximum shown for the SBA and Exam columns: 100 for KG, 50 for everyone else.
export const scoreMax = (level) => (isKgLevel(level) ? 100 : 50);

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

  if (isKgLevel(level)) {
    const sba = sbaRaw ? roundHalfUp((sbaRaw / 60) * 100) : 0;
    const examScore = roundHalfUp(exam);
    // Older KG records have only an exam mark: keep their total as the exam.
    const total = sbaRaw ? roundHalfUp((sba + examScore) / 2) : examScore;
    return { examOnly: false, sbaRaw, sba, examScore, total };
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