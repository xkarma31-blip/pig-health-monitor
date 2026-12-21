/**
 * Dependency-free CSV cell encoding.
 *
 * Kept out of data-export.ts so the spreadsheet-injection guard is testable
 * under the plain Node/tsx runner (data-export pulls in react-native for
 * sharing).
 */

/**
 * Characters Excel / Google Sheets treat as the start of a FORMULA. A text
 * cell beginning with one of these is executed on open (CSV injection), so it
 * is prefixed with an apostrophe. Pure numbers (`-12.5`, `+3`) are exempt so
 * numeric readings stay numeric.
 */
const FORMULA_PREFIX = /^[=+\-@\t\r]/;

/** Escape a CSV cell: neutralise formulas, then quote when needed. */
export function csvCell(value: unknown): string {
  if (value == null) return '';
  let s = String(value);
  if (FORMULA_PREFIX.test(s) && !Number.isFinite(Number(s))) s = `'${s}`;
  if (s.includes(',') || s.includes('"') || s.includes('\n') || s.includes('\r')) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}
