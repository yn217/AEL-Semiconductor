-- v0.95 replacement candidate: new isolated derived DB after index-v1.sql.
-- Do NOT combine with combination-index-candidate.sql or use on a live DB.
-- Source sidecars remain authoritative. Not an approved migration.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE UNIQUE INDEX m2_record_typed_identity ON record(snapshot_id,entity_id,kind,revision,content_digest);
CREATE TABLE comb_record (
 snapshot_id TEXT NOT NULL REFERENCES snapshot(snapshot_id) ON DELETE CASCADE,
 entity_id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('DecisionTable','OperationDefinition','InteractionCase','ExplorationPlan','GapRecord','GapAction','DomainDefinition','ResourceDefinition','ObservableDefinition','CaseAssessment')),
 revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision BETWEEN 1 AND 9007199254740991),
 content_digest TEXT NOT NULL CHECK(length(content_digest)=64 AND content_digest NOT GLOB '*[^0-9a-f]*'),
 json TEXT NOT NULL CHECK(json_valid(json)),
 PRIMARY KEY(snapshot_id,entity_id),
 UNIQUE(snapshot_id,entity_id,kind),
 FOREIGN KEY(snapshot_id,entity_id,kind,revision,content_digest)
   REFERENCES record(snapshot_id,entity_id,kind,revision,content_digest) ON DELETE CASCADE
);
CREATE INDEX comb_record_kind ON comb_record(snapshot_id,kind,entity_id);
CREATE TABLE comb_table (
 snapshot_id TEXT NOT NULL, table_id TEXT NOT NULL,
 record_kind TEXT NOT NULL DEFAULT 'DecisionTable' CHECK(record_kind='DecisionTable'),
 PRIMARY KEY(snapshot_id,table_id),
 FOREIGN KEY(snapshot_id,table_id,record_kind) REFERENCES comb_record(snapshot_id,entity_id,kind) ON DELETE CASCADE
);
CREATE TABLE comb_case (
 snapshot_id TEXT NOT NULL, table_id TEXT NOT NULL, case_id TEXT NOT NULL,
 ordinal TEXT NOT NULL CHECK(length(ordinal)>0 AND ordinal NOT GLOB '*[^0-9]*' AND (ordinal='0' OR substr(ordinal,1,1)<>'0')),
 evaluation_digest TEXT NOT NULL, json TEXT NOT NULL CHECK(json_valid(json)),
 PRIMARY KEY(snapshot_id,table_id,case_id), UNIQUE(snapshot_id,table_id,ordinal),
 FOREIGN KEY(snapshot_id,table_id) REFERENCES comb_table ON DELETE CASCADE
);
CREATE INDEX comb_case_ordinal ON comb_case(snapshot_id,table_id,length(ordinal),ordinal,case_id);
CREATE TABLE comb_case_cell (
 snapshot_id TEXT NOT NULL, table_id TEXT NOT NULL, case_id TEXT NOT NULL, output_id TEXT NOT NULL,
 specification_state TEXT NOT NULL CHECK(specification_state IN ('defined','undefined','unknown','conflict','needs_review')),
 json TEXT NOT NULL CHECK(json_valid(json)),
 PRIMARY KEY(snapshot_id,table_id,case_id,output_id),
 FOREIGN KEY(snapshot_id,table_id,case_id) REFERENCES comb_case ON DELETE CASCADE
);
CREATE INDEX comb_cell_state ON comb_case_cell(snapshot_id,table_id,specification_state,case_id);
CREATE TABLE comb_operation (
 snapshot_id TEXT NOT NULL, operation_id TEXT NOT NULL,
 record_kind TEXT NOT NULL DEFAULT 'OperationDefinition' CHECK(record_kind='OperationDefinition'),
 PRIMARY KEY(snapshot_id,operation_id),
 FOREIGN KEY(snapshot_id,operation_id,record_kind) REFERENCES comb_record(snapshot_id,entity_id,kind) ON DELETE CASCADE
);
CREATE TABLE comb_interaction (
 snapshot_id TEXT NOT NULL, case_id TEXT NOT NULL, semantic_key TEXT,
 record_kind TEXT NOT NULL DEFAULT 'InteractionCase' CHECK(record_kind='InteractionCase'),
 PRIMARY KEY(snapshot_id,case_id),
 FOREIGN KEY(snapshot_id,case_id,record_kind) REFERENCES comb_record(snapshot_id,entity_id,kind) ON DELETE CASCADE
);
CREATE INDEX comb_interaction_key ON comb_interaction(snapshot_id,semantic_key);
CREATE TABLE comb_occurrence (
 snapshot_id TEXT NOT NULL, case_id TEXT NOT NULL, occurrence_id TEXT NOT NULL,
 operation_id TEXT NOT NULL, phase_id TEXT NOT NULL,
 PRIMARY KEY(snapshot_id,case_id,occurrence_id),
 FOREIGN KEY(snapshot_id,case_id) REFERENCES comb_interaction ON DELETE CASCADE,
 FOREIGN KEY(snapshot_id,operation_id) REFERENCES comb_operation
);
CREATE INDEX comb_occ_operation ON comb_occurrence(snapshot_id,operation_id,case_id);
CREATE TABLE comb_pair (
 snapshot_id TEXT NOT NULL, case_id TEXT NOT NULL, relation_kind TEXT NOT NULL CHECK(relation_kind IN ('same_edge','before','during','overlap','interrupted_by')),
 operation_a TEXT NOT NULL, operation_b TEXT NOT NULL,
 CHECK(relation_kind <> 'same_edge' OR operation_a <= operation_b),
 PRIMARY KEY(snapshot_id,case_id,relation_kind,operation_a,operation_b),
 FOREIGN KEY(snapshot_id,case_id) REFERENCES comb_interaction ON DELETE CASCADE,
 FOREIGN KEY(snapshot_id,operation_a) REFERENCES comb_operation,
 FOREIGN KEY(snapshot_id,operation_b) REFERENCES comb_operation
);
CREATE INDEX comb_pair_lookup ON comb_pair(snapshot_id,relation_kind,operation_a,operation_b,case_id);
CREATE TABLE comb_gap (
 snapshot_id TEXT NOT NULL, gap_id TEXT NOT NULL,
 review_state TEXT NOT NULL CHECK(review_state IN ('candidate','confirmed','rejected','stale')),
 disposition TEXT NOT NULL CHECK(disposition IN ('open','needs_input','draft_ready','awaiting_change','recheck','resolved','accepted_risk')),
 head_action_id TEXT,
 head_action_kind TEXT NOT NULL DEFAULT 'GapAction' CHECK(head_action_kind='GapAction'), json TEXT NOT NULL CHECK(json_valid(json)),
 record_kind TEXT NOT NULL DEFAULT 'GapRecord' CHECK(record_kind='GapRecord'),
 PRIMARY KEY(snapshot_id,gap_id),
 FOREIGN KEY(snapshot_id,gap_id,record_kind) REFERENCES comb_record(snapshot_id,entity_id,kind) ON DELETE CASCADE,
 FOREIGN KEY(snapshot_id,head_action_id,head_action_kind) REFERENCES comb_record(snapshot_id,entity_id,kind)
);
CREATE INDEX comb_gap_state ON comb_gap(snapshot_id,review_state,disposition,gap_id);
-- 2 is still a candidate format; filename + manifest distinguishes this variant.
PRAGMA user_version = 2;
COMMIT;
