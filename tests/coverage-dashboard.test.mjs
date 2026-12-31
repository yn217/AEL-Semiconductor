import assert from "node:assert/strict";
import { createCoverageController } from "../viewer/features/coverage/coverage-dashboard.mjs";
import { coverageWorkTarget } from "../viewer/features/coverage/coverage-resolution.mjs";

assert.deepEqual(coverageWorkTarget("COV-005"), {kind:"source", id:"source-map-open"});
assert.deepEqual(coverageWorkTarget("COV-019"), {kind:"tool", id:"formal-verification-open"});
assert.deepEqual(coverageWorkTarget("COV-021"), {kind:"tool", id:"rtl-semantic-review-open"});
assert.equal(coverageWorkTarget("UNKNOWN"), null);

const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; };

// stale aggregate response is discarded after the filter changes
{
  const pending = [deferred(), deferred()];
  let n = 0;
  const c = createCoverageController(() => pending[n++].promise, async () => ({}));
  const first = c.setFilters({ profileId: "a" });
  const second = c.setFilters({ profileId: "b" });
  pending[1].resolve({ scopeDigest: "B" });
  pending[0].resolve({ scopeDigest: "A" });
  assert.equal(await first, false);
  assert.equal(await second, true);
  assert.equal(c.state.aggregate.scopeDigest, "B");
}

// detail with mismatching scopeDigest is rejected as stale
{
  const c = createCoverageController(async () => ({ scopeDigest: "A" }), async () => ({ scopeDigest: "X", members: [1] }));
  await c.setFilters({ profileId: "a" });
  assert.equal(await c.openMetric("passed"), false);
  assert.equal(c.state.status, "stale");
  assert.equal(c.state.members, null);
}

// matching digest is accepted; filter change clears details
{
  const c = createCoverageController(async () => ({ scopeDigest: "A" }), async () => ({ scopeDigest: "A", members: [1] }));
  await c.setFilters({ profileId: "a" });
  assert.equal(await c.openMetric("passed"), true);
  await c.setFilters({ profileId: "b" });
  assert.equal(c.state.members, null);
}

// unknown denominators show a dash, not zero
{
  const c = createCoverageController(async () => ({}), async () => ({}));
  assert.equal(c.cell({ numerator: 0, denominator: 0 }).text, "—");
  assert.equal(c.cell(null).reason, "not-measured");
  assert.equal(c.cell({ numerator: 1, denominator: 2 }).text, "1/2");
}
console.log("coverage-dashboard: ok");
