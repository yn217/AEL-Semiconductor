# SEC-032 Coverage Dashboard

The viewer lazily loads a read-only dashboard over the current scope and SEC-025 snapshots.
The 24 metric families remain separate, with explicit axis, state and numerator/denominator.
No combined completion percentage is calculated. The detail and document/group projections
are paged. A selected metric checks its source token before displaying freshness.
The Gate view reevaluates the latest approved policy against current inputs on demand.

The API is `GET /api/v1/coverage-dashboard` with snapshot and optional scope, mode,
metric snapshot ID, page offset/limit and detail filters. Data is local and read-only.
The current matrix groups indexed members by document and secondary group. Families
without such groups have no matrix cells. Hierarchy comparisons, saved views, full
evidence navigation, AI quality tabs and planner handoff remain follow-up work.
