# Gap draft work contract review

The additive read-only `GET /api/v1/gap-draft-work` provides the next page of candidate work for one current draft revision. It binds the snapshot, profile, case, expectation and draft ID. The server resolves the anchor from the saved draft and never accepts a caller-selected anchor. It returns at most 50 requirements per page, with explicit totals and next offset.

The route uses the existing local session authorization. Invalid input returns 400 and a changed snapshot, profile or draft basis returns 409. Existing draft and export responses remain unchanged. Work is a candidate and execution remains unassessed. No write or approval is performed.

Compatibility review covers existing clients and bounded response size. The optional requirement and collection parameters must be supplied together. They page obligations or patterns for one requirement after checking that it belongs to the draft anchor scope. Existing clients without these parameters retain the original response. Independent acceptance remains pending.
