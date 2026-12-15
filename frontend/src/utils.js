// Small pure helpers (unit tested in utils.test.js).

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // FR-10
export const ALLOWED_TYPES = ["image/jpeg", "image/png"];
export const MAX_INGREDIENTS = 10;

/** FR-10: returns a clear message if the file is not a JPEG/PNG up to 5 MB, otherwise null. */
export function validateImageFile(file) {
  if (!file) return "Choose a photo of your meal first.";
  if (!ALLOWED_TYPES.includes(file.type)) {
    return "Only JPEG and PNG photos are accepted. Please choose a .jpg, .jpeg or .png file.";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `This photo is ${(file.size / 1024 / 1024).toFixed(1)} MB. The limit is 5 MB, please choose a smaller photo.`;
  }
  if (file.size === 0) return "This file is empty. Please choose another photo.";
  return null;
}

export function formatNumber(value, digits = 1) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "-";
  return number.toFixed(digits).replace(/\.0+$/, "");
}

export function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Build the PUT body (full replacement) from a meal and its edited ingredient rows (FR-12). */
export function buildUpdateBody(meal, rows) {
  const body = {
    title: meal.title,
    mealType: meal.mealType,
    eatenAt: meal.eatenAt,
    imagePath: meal.imagePath,
    ingredients: rows.map((row) => ({
      name: String(row.name).trim(),
      grams: Number(row.grams),
      confidence: row.confidence ?? 1,
    })),
  };
  if (meal.notes) body.notes = meal.notes;
  return body;
}

/** Client-side check of edited rows; returns { [rowIndex]: message }. The server validates again. */
export function validateRows(rows) {
  const errors = {};
  rows.forEach((row, index) => {
    const name = String(row.name ?? "").trim();
    const grams = Number(row.grams);
    if (name.length < 2) errors[index] = "Enter an ingredient name (at least 2 characters).";
    else if (!Number.isFinite(grams) || grams <= 0 || grams > 2000) errors[index] = "Grams must be between 1 and 2000.";
  });
  return errors;
}
