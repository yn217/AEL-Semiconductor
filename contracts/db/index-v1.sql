-- SAEL v0.4 derived index, NOT source of truth.
PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;
CREATE TABLE snapshot (
  snapshot_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revision TEXT NOT NULL,
  dirty INTEGER NOT NULL CHECK(dirty IN (0,1)), profile_id TEXT NOT NULL,
  profile_digest TEXT NOT NULL, parser_version TEXT NOT NULL,
  schema_version INTEGER NOT NULL, created_at TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('ready','partial','indexing','failed'))
);
CREATE TABLE record (
  snapshot_id TEXT NOT NULL REFERENCES snapshot ON DELETE CASCADE,
  entity_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK(revision>0), content_digest TEXT NOT NULL,
  source_path TEXT NOT NULL, json TEXT NOT NULL CHECK(json_valid(json)),
  PRIMARY KEY(snapshot_id,entity_id)
);
CREATE INDEX record_kind ON record(snapshot_id,kind,entity_id);
CREATE TABLE artifact (
  snapshot_id TEXT NOT NULL, artifact_id TEXT NOT NULL, path TEXT NOT NULL,
  content_hash TEXT NOT NULL, artifact_kind TEXT NOT NULL, parse_level TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,artifact_id), UNIQUE(snapshot_id,path),
  FOREIGN KEY(snapshot_id,artifact_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE
);
CREATE TABLE anchor (
  snapshot_id TEXT NOT NULL, anchor_id TEXT NOT NULL, artifact_id TEXT NOT NULL,
  resolution TEXT NOT NULL CHECK(resolution IN ('resolved','ambiguous','missing','unsupported','partial')),
  PRIMARY KEY(snapshot_id,anchor_id),
  FOREIGN KEY(snapshot_id,anchor_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,artifact_id) REFERENCES artifact(snapshot_id,artifact_id)
);
CREATE TABLE anchor_span (
  snapshot_id TEXT NOT NULL, anchor_id TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal>=0),
  artifact_id TEXT NOT NULL, start_byte INTEGER NOT NULL CHECK(start_byte>=0),
  end_byte INTEGER NOT NULL CHECK(end_byte>start_byte), span_json TEXT NOT NULL CHECK(json_valid(span_json)),
  PRIMARY KEY(snapshot_id,anchor_id,ordinal),
  FOREIGN KEY(snapshot_id,anchor_id) REFERENCES anchor ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,artifact_id) REFERENCES artifact(snapshot_id,artifact_id)
);
CREATE INDEX span_lookup ON anchor_span(snapshot_id,artifact_id,start_byte,end_byte);
CREATE TABLE trace (
  snapshot_id TEXT NOT NULL, trace_id TEXT NOT NULL,
  from_id TEXT NOT NULL, from_field_id TEXT, to_id TEXT NOT NULL, to_field_id TEXT,
  relation TEXT NOT NULL, role TEXT NOT NULL, review_state TEXT NOT NULL,
  resolution_state TEXT NOT NULL, target_digest TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,trace_id),
  FOREIGN KEY(snapshot_id,trace_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,from_id) REFERENCES record(snapshot_id,entity_id),
  FOREIGN KEY(snapshot_id,to_id) REFERENCES record(snapshot_id,entity_id)
);
CREATE INDEX trace_outgoing ON trace(snapshot_id,from_id,from_field_id,relation);
CREATE INDEX trace_incoming ON trace(snapshot_id,to_id,to_field_id,relation);
CREATE TABLE trace_anchor (
  snapshot_id TEXT NOT NULL, trace_id TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal>=0),
  anchor_id TEXT NOT NULL, role TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,trace_id,ordinal),
  FOREIGN KEY(snapshot_id,trace_id) REFERENCES trace ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,anchor_id) REFERENCES anchor
);
CREATE INDEX trace_by_anchor ON trace_anchor(snapshot_id,anchor_id);
CREATE TABLE pattern_checkpoint (
  snapshot_id TEXT NOT NULL, pattern_id TEXT NOT NULL, checkpoint_id TEXT NOT NULL,
  stimulus_id TEXT NOT NULL, expected TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,pattern_id,checkpoint_id),
  FOREIGN KEY(snapshot_id,pattern_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE
);
CREATE TABLE obligation (
  snapshot_id TEXT NOT NULL, obligation_id TEXT NOT NULL, requirement_id TEXT NOT NULL,
  acceptance_id TEXT NOT NULL, viewpoint TEXT NOT NULL, applicability TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,obligation_id),
  FOREIGN KEY(snapshot_id,obligation_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,requirement_id) REFERENCES record(snapshot_id,entity_id)
);
CREATE INDEX obligation_requirement ON obligation(snapshot_id,requirement_id,acceptance_id);
CREATE TABLE checkpoint_obligation (
  snapshot_id TEXT NOT NULL, pattern_id TEXT NOT NULL, checkpoint_id TEXT NOT NULL, obligation_id TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,pattern_id,checkpoint_id,obligation_id),
  FOREIGN KEY(snapshot_id,pattern_id,checkpoint_id) REFERENCES pattern_checkpoint ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,obligation_id) REFERENCES obligation
);
CREATE TABLE evidence_result (
  snapshot_id TEXT NOT NULL, evidence_id TEXT NOT NULL, pattern_id TEXT NOT NULL, checkpoint_id TEXT NOT NULL,
  status TEXT NOT NULL, freshness TEXT NOT NULL, provenance TEXT NOT NULL, reason TEXT NOT NULL,
  PRIMARY KEY(snapshot_id,evidence_id,pattern_id,checkpoint_id),
  FOREIGN KEY(snapshot_id,evidence_id) REFERENCES record(snapshot_id,entity_id) ON DELETE CASCADE,
  FOREIGN KEY(snapshot_id,pattern_id,checkpoint_id) REFERENCES pattern_checkpoint
);
CREATE TABLE diagnostic (
  snapshot_id TEXT NOT NULL REFERENCES snapshot ON DELETE CASCADE,
  diagnostic_id TEXT NOT NULL, rule_id TEXT NOT NULL, severity TEXT NOT NULL,
  entity_id TEXT, artifact_id TEXT, blocking INTEGER NOT NULL CHECK(blocking IN (0,1)),
  json TEXT NOT NULL CHECK(json_valid(json)), PRIMARY KEY(snapshot_id,diagnostic_id)
);
CREATE INDEX diagnostic_filter ON diagnostic(snapshot_id,blocking,severity,rule_id);
-- Search rows are derived and rebuilt atomically with the index.
CREATE VIRTUAL TABLE search_fts USING fts5(snapshot_id UNINDEXED, entity_id UNINDEXED,
  title, body, identifiers, tokenize='trigram');
