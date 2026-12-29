// Two-page check of a rendered CV (design decision 9). The CV renders one `.sheet` per page with
// `min-height: 296mm`; an overflowing sheet grows taller and the browser prints an extra page.
// Pure over a Document so it can be tested with any crafted HTML; the 296 mm probe gives the
// pixel height of one A4 page in that document's own zoom, with a 1 px tolerance.

export const SHEET_SELECTOR = ".sheet";
export const SHEET_PROBE_HEIGHT = "296mm";
export const SHEET_TOLERANCE_PX = 1;
export const MAX_SHEETS = 2;

export type SheetMeasurement = {
  /** How many `.sheet` sections the document has. */
  sheets: number;
  /** The 1-based sheet that overflows the two pages, or null when the CV fits. */
  overflow: number | null;
};

export function measureSheets(doc: Document): SheetMeasurement {
  const sheets = Array.from(doc.querySelectorAll<HTMLElement>(SHEET_SELECTOR));
  if (sheets.length === 0) return { sheets: 0, overflow: null };
  const root = doc.body ?? doc.documentElement;
  const probe = doc.createElement("div");
  probe.setAttribute("aria-hidden", "true");
  probe.style.height = SHEET_PROBE_HEIGHT;
  probe.style.width = "0";
  probe.style.position = "absolute";
  probe.style.visibility = "hidden";
  probe.style.pointerEvents = "none";
  root.appendChild(probe);
  const page = probe.getBoundingClientRect().height;
  probe.remove();
  for (const [index, sheet] of sheets.entries()) {
    if (sheet.getBoundingClientRect().height > page + SHEET_TOLERANCE_PX) {
      return { sheets: sheets.length, overflow: index + 1 };
    }
  }
  // Sheets can also be too many while each one fits its own page.
  if (sheets.length > MAX_SHEETS) return { sheets: sheets.length, overflow: MAX_SHEETS + 1 };
  return { sheets: sheets.length, overflow: null };
}

export function overflowWarning(measurement: SheetMeasurement | null): string | null {
  if (!measurement || measurement.overflow === null) return null;
  return `The CV is longer than two pages (page ${measurement.overflow} overflows)`;
}
