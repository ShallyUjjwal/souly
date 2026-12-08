/**
 * Converts free-text filter input into the JSON type the backend's query
 * builder requires for the column (numbers for numeric columns, booleans for
 * boolean columns, ISO strings for dates). The backend rejects mismatches, so
 * converting here turns a confusing server error into an inline hint.
 */

const NUMERIC = new Set(["integer", "float", "numeric", "decimal", "bigint"]);

export type ParsedFilterValue =
  | { ok: true; value: string | number | boolean | (string | number | boolean)[] | undefined }
  | { ok: false; error: string };

function one(raw: string, columnType: string): { ok: true; value: string | number | boolean } | { ok: false; error: string } {
  const text = raw.trim();
  if (NUMERIC.has(columnType)) {
    const number = Number(text.replace(/,/g, ""));
    if (text === "" || !Number.isFinite(number)) return { ok: false, error: `“${text}” is not a number.` };
    return { ok: true, value: number };
  }
  if (columnType === "boolean") {
    const lowered = text.toLowerCase();
    if (["true", "yes", "1"].includes(lowered)) return { ok: true, value: true };
    if (["false", "no", "0"].includes(lowered)) return { ok: true, value: false };
    return { ok: false, error: "Use true or false." };
  }
  if (columnType === "date" || columnType === "datetime") {
    if (Number.isNaN(Date.parse(text))) return { ok: false, error: "Use an ISO date, for example 2024-01-31." };
  }
  return { ok: true, value: text };
}

export function parseFilterValue(raw: string, columnType: string, operator: string): ParsedFilterValue {
  if (operator === "is_null" || operator === "not_null") return { ok: true, value: undefined };
  if (!raw.trim()) return { ok: false, error: "Enter a value." };
  if (operator === "in" || operator === "between") {
    const parts = raw.split(",").map((part) => part.trim()).filter(Boolean);
    if (operator === "between" && parts.length !== 2) return { ok: false, error: "Enter two values: from, to." };
    const values: (string | number | boolean)[] = [];
    for (const part of parts) {
      const parsed = one(part, columnType);
      if (!parsed.ok) return parsed;
      values.push(parsed.value);
    }
    return { ok: true, value: values };
  }
  return one(raw, columnType);
}
