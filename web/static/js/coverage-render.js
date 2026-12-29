/* Pure helpers for the Coverage overview summary cards.
 *
 * The fourth card mirrors AMD's "All Registrations": the total of every
 * backend's registered tests (backend_summary[*].total), with the disabled
 * count kept in the caption. The overview payload already carries both
 * numbers per backend, so nothing is recomputed from raw records and no data
 * source is added.
 */

function backendRows(data) {
  const summary = data && typeof data === "object" ? data.backend_summary : null;
  if (!summary || typeof summary !== "object" || Array.isArray(summary)) return [];
  return Object.keys(summary)
    .map((name) => summary[name])
    .filter((row) => row && typeof row === "object" && !Array.isArray(row));
}

function finite(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

/**
 * All registrations across every backend (sum of backend_summary[*].total).
 * Returns null when the payload has no usable backend totals, so the card can
 * show "—" instead of a fake 0.
 */
export function allRegistrations(data) {
  let total = 0;
  let found = false;
  for (const row of backendRows(data)) {
    const value = finite(row.total);
    if (value === null) continue;
    total += value;
    found = true;
  }
  return found ? total : null;
}

/**
 * Disabled registrations across every backend (sum of
 * backend_summary[*].disabled), falling back to disabled_tests.length when
 * only the record list is present. Returns null when neither is available.
 */
export function allDisabledRegistrations(data) {
  let total = 0;
  let found = false;
  for (const row of backendRows(data)) {
    const value = finite(row.disabled);
    if (value === null) continue;
    total += value;
    found = true;
  }
  if (found) return total;
  if (data && Array.isArray(data.disabled_tests)) return data.disabled_tests.length;
  return null;
}
