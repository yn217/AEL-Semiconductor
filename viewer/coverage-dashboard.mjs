// Coverage dashboard fetch coordination: stale responses are dropped and
// details are accepted only when their scopeDigest matches the aggregate.
export function scopeKey(filters) {
  return JSON.stringify([filters.profileId ?? null, filters.runId ?? null, filters.requirementIds ? [...filters.requirementIds].sort() : null]);
}

export function createCoverageController(fetchAggregate, fetchMembers) {
  let seq = 0;
  const state = { filters: null, aggregate: null, members: null, error: null, status: "idle" };

  async function setFilters(filters) {
    const ticket = ++seq;
    state.filters = filters;
    state.aggregate = state.members = state.error = null;
    state.status = "loading";
    try {
      const aggregate = await fetchAggregate(filters);
      if (ticket !== seq) return false;
      state.aggregate = aggregate;
      state.status = "ready";
      return true;
    } catch (error) {
      if (ticket !== seq) return false;
      state.error = error;
      state.status = "error";
      return false;
    }
  }

  async function openMetric(metric) {
    const ticket = ++seq;
    const aggregate = state.aggregate;
    if (!aggregate) return false;
    try {
      const detail = await fetchMembers(state.filters, metric);
      if (ticket !== seq) return false;
      if (detail.scopeDigest !== aggregate.scopeDigest) {
        state.members = null;
        state.status = "stale";
        return false;
      }
      state.members = detail;
      state.status = "ready";
      return true;
    } catch (error) {
      if (ticket !== seq) return false;
      state.error = error;
      state.status = "error";
      return false;
    }
  }

  // Unknown counts are reported as-is; a missing count stays null, never 0.
  function cell(slice) {
    if (!slice || !slice.denominator) return { text: "—", reason: slice ? "denominator-unknown" : "not-measured" };
    return { text: `${slice.numerator}/${slice.denominator}`, reason: null };
  }

  return { state, setFilters, openMetric, cell };
}
