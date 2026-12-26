# SEC-034 local review persistence

The viewer records human decisions against published coverage members. Preview fixes the
target, policy, decision and expected version. A SQLite transaction checks the version and
idempotency key before recording. Stale metrics cannot be approved. Human decisions remain
separate from SEC-025 coverage counts until an explicit integration is implemented.

Configure the local `.sael/human-review-policy.json` outside version control. Example:

```json
{
  "revision": "RP-1",
  "actors": {"reviewer-a": ["DOMAIN_OWNER"]},
  "targetAuthors": {"TARGET-ID": "author-b"},
  "families": {
    "COV-004": {"kind": "REV-H002", "roles": ["DOMAIN_OWNER"], "evidence": ["SOURCE_REFS"], "decisions": 1}
  }
}
```

An unknown author blocks approval. Actor names are locally asserted and are not authenticated
identities. Protect the project directory and policy with OS permissions. Multi-user identity
verification, dependency queues, evidence navigation and Gate integration remain
unimplemented. The policy is never created automatically.

Bulk approval is opt-in. The local policy may contain `bulkTargets` keyed by scope binding,
published metric ID and member ID. Each member must include every `human_review.GROUP_KEY`
field, matching scope, target and policy revisions, `severity` (P2 or P3),
`equivalence: "proven"` and nonempty `evidenceRefs`. These are reviewer-maintained
classifications. Missing classifications, blockers and unequal group fields prevent bulk
approval. Preview shows the selected targets and evidence. Confirmation records each
decision in one transaction using the individual approval rules. New members do not inherit
decisions. Local actor identities remain unauthenticated.
