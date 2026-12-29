import test from "node:test";
import assert from "node:assert/strict";

import {
  allDisabledRegistrations,
  allRegistrations,
} from "../../web/static/js/coverage-render.js";

/* Realistic snapshot-shaped backend rows: 4 table backends + extra backends. */
function overview() {
  return {
    backend_summary: {
      CUDA: { total: 2210, enabled: 2187, disabled: 23, per_commit: 2012, nightly: 175 },
      NPU: { total: 354, enabled: 333, disabled: 21, per_commit: 129, nightly: 204 },
      AMD: { total: 1378, enabled: 1300, disabled: 78, per_commit: 1189, nightly: 111 },
      CPU: { total: 1485, enabled: 1479, disabled: 6, per_commit: 1468, nightly: 11 },
      XPU: { total: 130, enabled: 127, disabled: 3, per_commit: 80, nightly: 47 },
      MUSA: { total: 7, enabled: 7, disabled: 0, per_commit: 4, nightly: 3 },
      MLX: { total: 30, enabled: 30, disabled: 0, per_commit: 30, nightly: 0 },
      MPS: { total: 6, enabled: 6, disabled: 0, per_commit: 6, nightly: 0 },
      PPU: { total: 29, enabled: 29, disabled: 0, per_commit: 27, nightly: 2 },
      MLU: { total: 24, enabled: 24, disabled: 0, per_commit: 23, nightly: 1 },
    },
    disabled_tests: new Array(131).fill({}),
  };
}

test("All Registrations sums every backend's total, not just the four table backends", () => {
  const data = overview();
  // 2210 + 354 + 1378 + 1485 + 130 + 7 + 30 + 6 + 29 + 24
  assert.equal(allRegistrations(data), 5653);
});

test("disabled caption sums every backend's disabled registrations", () => {
  assert.equal(allDisabledRegistrations(overview()), 131);
});

test("fixture reconciliation: totals = enabled + disabled per backend", () => {
  const rows = Object.values(overview().backend_summary);
  assert.equal(
    rows.reduce((sum, row) => sum + row.total, 0),
    rows.reduce((sum, row) => sum + row.enabled + row.disabled, 0)
  );
  assert.equal(
    allRegistrations(overview()) - allDisabledRegistrations(overview()),
    rows.reduce((sum, row) => sum + row.enabled, 0)
  );
});

test("disabled falls back to the disabled_tests record list when backend rows omit disabled", () => {
  const data = {
    backend_summary: { NPU: { total: 9 }, CUDA: { total: 3 } },
    disabled_tests: [{}, {}],
  };
  assert.equal(allRegistrations(data), 12);
  assert.equal(allDisabledRegistrations(data), 2);
});

test("never fabricates 0: missing payload / missing totals return null", () => {
  assert.equal(allRegistrations(null), null);
  assert.equal(allRegistrations({}), null);
  assert.equal(allDisabledRegistrations({}), null);
  assert.equal(allRegistrations({ backend_summary: {} }), null);
  assert.equal(allDisabledRegistrations({ backend_summary: { NPU: { total: 9 } } }), null);
  assert.equal(allRegistrations({ backend_summary: { NPU: { total: null }, CUDA: { enabled: 3 } } }), null);
});

test("a real zero total is kept as 0, not treated as unknown", () => {
  const data = { backend_summary: { NPU: { total: 0, disabled: 0 } }, disabled_tests: [] };
  assert.equal(allRegistrations(data), 0);
  assert.equal(allDisabledRegistrations(data), 0);
});
