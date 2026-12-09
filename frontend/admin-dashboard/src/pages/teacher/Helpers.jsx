// src/pages/teacher/helpers.js
//
// Pure functions only — no React, no API calls.
// Each function is independently testable.

import { CHAR_SCORE_GRADES, GRADE_REMARK } from "./constants";
import { scoreResult, isPreschoolLevel } from "../../utils/sbaScoring";

export const computeTotal = (values, level) => scoreResult(values, level).total;

// Basic 1 to JHS: numeric 1-9 scale.
const THRESHOLDS_B79 = [
  [80, "1"], [70, "2"], [60, "3"], [50, "4"],
  [40, "5"], [30, "6"], [20, "7"], [10, "8"], [0, "9"],
];
// Nursery / KG keep the letter scale.
const THRESHOLDS_B16 = [
  [90, "A"], [80, "B"], [60, "C"], [55, "D"],
  [50, "E"], [45, "E2"], [40, "E3"], [35, "E4"], [0, "E5"],
];

export const gradeFromTotal = (total, level = "basic_7_9") => {
  const thresholds = isPreschoolLevel(level) ? THRESHOLDS_B16 : THRESHOLDS_B79;
  for (const [min, grade] of thresholds) {
    if (total >= min) return grade;
  }
  return thresholds[thresholds.length - 1][1];
};

// ── Formatting helpers ────────────────────────────────────────────────────

/**
 * Ordinal formatter: 1 → "1st", 2 → "2nd", etc.
 * Returns "—" for null/undefined.
 */
export const fmtPos = (n) => {
  if (n == null) return "—";
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
};

// ── Character assessment helpers ──────────────────────────────────────────

/**
 * Returns the grade info object for a character score (0–100).
 * Returns null if score is empty/null.
 */
export const charScoreGrade = (score) => {
  if (score === "" || score === null || score === undefined) return null;
  const n = parseFloat(score);
  return (
    CHAR_SCORE_GRADES.find((g) => n >= g.min) ??
    CHAR_SCORE_GRADES[CHAR_SCORE_GRADES.length - 1]
  );
};

/**
 * Returns the grade info for a career skill score.
 * Returns null if score is not a valid number.
 */
export const careerScoreGrade = (score) => {
  const n = parseFloat(score);
  if (isNaN(n)) return null;
  if (n >= 90) return { grade: "A", label: "Excellent", color: "#16a34a", bg: "bg-emerald-100 text-emerald-800" };
  if (n >= 80) return { grade: "B", label: "Very Good", color: "#0284c7", bg: "bg-blue-100 text-blue-800"       };
  if (n >= 60) return { grade: "C", label: "Good",      color: "#0891b2", bg: "bg-cyan-100 text-cyan-800"       };
  if (n >= 50) return { grade: "D", label: "Average",   color: "#ca8a04", bg: "bg-yellow-100 text-yellow-800"   };
  return { grade: "F", label: "Fail", color: "#dc2626", bg: "bg-red-100 text-red-800" };
};

/**
 * Returns the default (blank) state for one student's character assessment form.
 */
export const mkDefaultCharState = () => ({
  cohort: "1st",
  areas: Object.fromEntries(
    ["punctuality", "comportment", "neatness", "studying_habits", "respect_friends", "respect_rules"]
      .map((key) => [key, { score: "", remarks: "" }])
  ),
  career: Object.fromEntries(
    ["instrument", "graphic", "culinary", "fashion", "hairdressing"]
      .map((key) => [key, { score: "", remarks: "", exam: "" }])
  ),
  teacher_name: "",
  teacher_sig:  "",
  teacher_date: "",
  trainer_name: "",
  trainer_sig:  "",
  trainer_date: "",
});

// ── Password strength ─────────────────────────────────────────────────────

/**
 * Returns a strength descriptor for a given password string.
 * Used by ChangePasswordModal.
 */
export const pwStrength = (pw) => {
  if (!pw) return { score: 0, label: "", color: "transparent", w: "0%" };
  let s = 0;
  if (pw.length >= 8)            s++;
  if (/[A-Z]/.test(pw))          s++;
  if (/[0-9]/.test(pw))          s++;
  if (/[^A-Za-z0-9]/.test(pw))  s++;
  const map = [
    { label: "Too short", color: "#f87171", w: "25%"  },
    { label: "Weak",      color: "#fb923c", w: "40%"  },
    { label: "Fair",      color: "#fbbf24", w: "60%"  },
    { label: "Good",      color: "#34d399", w: "80%"  },
    { label: "Strong",    color: "#16a34a", w: "100%" },
  ];
  return { score: s, ...map[Math.min(s, map.length - 1)] };
};

// ── Grade remark lookup ───────────────────────────────────────────────────

/**
 * Convenience wrapper so components don't import GRADE_REMARK directly.
 */
export const getGradeInfo = (grade) => GRADE_REMARK[grade] ?? null;