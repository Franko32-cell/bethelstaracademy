// Ready-made phrases for the report-card "Interest", "Attitude" and
// "Class Teacher Remark" fields. Edit the text here to change the dropdowns
// everywhere (admin Reports page and teacher portal).

export const TEACHER_REMARK_GROUPS = [
  { group: "Physical Education", options: [
    "Demonstrates teamwork and sportsmanship.",
    "Shows improvement in physical skills (e.g., running, jumping, throwing).",
    "Participates actively in games and activities.",
  ]},
  { group: "Reading and Literature", options: [
    "Reads with expression and fluency.",
    "Shows understanding of stories and characters.",
    "Enjoys reading and discussing books.",
  ]},
  { group: "Science and Technology", options: [
    "Conducts experiments with curiosity and enthusiasm.",
    "Shows understanding of scientific concepts.",
    "Uses technology to learn and create.",
  ]},
  { group: "Social Studies", options: [
    "Shows interest in different cultures and histories.",
    "Participates in class discussions and debates.",
    "Demonstrates empathy and understanding of different perspectives.",
  ]},
  { group: "Mathematics", options: [
    "Solves problems with logic and reasoning.",
    "Shows understanding of mathematical concepts.",
    "Applies math skills to real-life situations.",
  ]},
  { group: "Language and Communication", options: [
    "Expresses thoughts and ideas clearly and confidently.",
    "Listens actively and responds appropriately.",
    "Uses language to persuade and negotiate.",
  ]},
  { group: "Critical Thinking and Problem-Solving", options: [
    "Thinks creatively and outside the box.",
    "Approaches problems with persistence and determination.",
    "Finds innovative solutions to challenges.",
  ]},
  { group: "Social and Emotional Learning", options: [
    "Shows self-awareness and self-regulation.",
    "Demonstrates empathy and understanding towards others.",
    "Builds positive relationships with peers and teachers.",
  ]},
];

export const INTEREST_GROUPS = [
  { group: "Academic Interests", options: [
    "Shows strong interest in Science, English, Math, Social Studies, RME, Creative Arts, Career Technology, Computing, French, OWOP, History.",
    "Problem solving: enjoys tackling challenging problems.",
    "Problem solving: finds satisfaction in developing solutions.",
    "Critical thinking: demonstrates a critical and analytical approach to learning.",
    "Critical thinking: enjoys examining information from different perspectives.",
    "Technology integration: shows enthusiasm for using technology to enhance learning.",
    "Technology integration: enjoys exploring new digital tools and platforms.",
  ]},
  { group: "Extracurricular Interests", options: [
    "Outdoors & nature: enjoys spending time outdoors.",
    "Outdoors & nature: shows a passion for nature and environmental issues.",
    "Games & puzzles: enjoys playing games and solving puzzles.",
    "Games & puzzles: demonstrates strategic thinking and problem-solving skills.",
  ]},
];

// Starter list for Attitude (not supplied by the school; edit freely).
export const ATTITUDE_GROUPS = [
  { group: "Attitude", options: [
    "Respectful and polite towards teachers and classmates.",
    "Hardworking and eager to learn.",
    "Cooperative and willing to help others.",
    "Positive and confident in class.",
    "Needs to show more focus and discipline in class.",
  ]},
];

// Add a picked phrase to whatever is already typed (keeps manual typing possible).
export const appendPhrase = (current, phrase, sep = " ") => {
  const cur = String(current || "").trim();
  if (!phrase) return cur;
  if (cur.includes(phrase)) return cur;
  return cur ? `${cur}${sep}${phrase}` : phrase;
};