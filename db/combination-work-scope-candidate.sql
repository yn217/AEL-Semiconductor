-- v0.95 isolated durable DB replacement candidate; NOT a live migration.
-- Separate durable local DB; not rebuilt with derived index.
-- No foreign keys across DBs. Snapshot availability checked by Core.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE exploration_run (
 run_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, profile_id TEXT NOT NULL,
 plan_id TEXT NOT NULL, plan_revision INTEGER NOT NULL CHECK(typeof(plan_revision)='integer' AND plan_revision BETWEEN 1 AND 9007199254740991), input_digest TEXT NOT NULL,
 run_revision INTEGER NOT NULL CHECK(typeof(run_revision)='integer' AND run_revision BETWEEN 1 AND 9007199254740991),
 state TEXT NOT NULL CHECK(state IN ('queued','running','pausing','paused','canceling','canceled','completed','partial','failed','stale')),
 total TEXT CHECK(total IS NULL OR (length(total)>0 AND total NOT GLOB '*[^0-9]*' AND (total='0' OR substr(total,1,1)<>'0'))),
 next_ordinal TEXT NOT NULL CHECK(length(next_ordinal)>0 AND next_ordinal NOT GLOB '*[^0-9]*' AND (next_ordinal='0' OR substr(next_ordinal,1,1)<>'0')),
 exhausted INTEGER NOT NULL CHECK(exhausted IN (0,1)),
 budget TEXT NOT NULL CHECK(length(budget)>0 AND budget NOT GLOB '*[^0-9]*' AND (budget='0' OR substr(budget,1,1)<>'0')),
 frozen_input_json TEXT NOT NULL CHECK(json_valid(frozen_input_json)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(project_id,snapshot_id,profile_id,plan_id,plan_revision),
 UNIQUE(project_id,run_id)
);
CREATE TABLE exploration_item (
 run_id TEXT NOT NULL REFERENCES exploration_run ON DELETE CASCADE,
 target_key TEXT NOT NULL, ordinal TEXT NOT NULL CHECK(length(ordinal)>0 AND ordinal NOT GLOB '*[^0-9]*' AND (ordinal='0' OR substr(ordinal,1,1)<>'0')),
 status TEXT NOT NULL CHECK(status IN ('queued','running','proposed','needs_review','blocked','failed','canceled','stale','reviewed')),
 revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision BETWEEN 1 AND 9007199254740991), attempts INTEGER NOT NULL DEFAULT 0 CHECK(typeof(attempts)='integer' AND attempts BETWEEN 0 AND 9007199254740991),
 lease_token TEXT, lease_until TEXT, output_json TEXT CHECK(output_json IS NULL OR json_valid(output_json)),
 evaluation_status TEXT NOT NULL CHECK(evaluation_status IN ('not_evaluated','valid','unknown','failed')),
 diagnostic_json TEXT NOT NULL CHECK(json_valid(diagnostic_json)),
 CHECK((status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status<>'running' AND lease_token IS NULL AND lease_until IS NULL)),
 PRIMARY KEY(run_id,target_key), UNIQUE(run_id,ordinal)
);
CREATE INDEX exploration_ready ON exploration_item(run_id,status,length(ordinal),ordinal,target_key);
CREATE TABLE exploration_attempt (
 run_id TEXT NOT NULL, target_key TEXT NOT NULL, attempt_no INTEGER NOT NULL CHECK(typeof(attempt_no)='integer' AND attempt_no BETWEEN 1 AND 9007199254740991),
 lease_token TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, result TEXT, detail_json TEXT CHECK(detail_json IS NULL OR json_valid(detail_json)),
 PRIMARY KEY(run_id,target_key,attempt_no), UNIQUE(run_id,lease_token),
 FOREIGN KEY(run_id,target_key) REFERENCES exploration_item ON DELETE CASCADE
);
CREATE TABLE exploration_dependency (
 run_id TEXT NOT NULL, target_key TEXT NOT NULL, depends_on TEXT NOT NULL CHECK(target_key<>depends_on),
 PRIMARY KEY(run_id,target_key,depends_on),
 FOREIGN KEY(run_id,target_key) REFERENCES exploration_item ON DELETE CASCADE,
 FOREIGN KEY(run_id,depends_on) REFERENCES exploration_item ON DELETE CASCADE
);
CREATE TABLE work_request (
 project_id TEXT NOT NULL, request_id TEXT NOT NULL, request_digest TEXT NOT NULL,
 run_id TEXT NOT NULL, response_json TEXT NOT NULL CHECK(json_valid(response_json)),
 PRIMARY KEY(project_id,request_id),
 FOREIGN KEY(project_id,run_id) REFERENCES exploration_run(project_id,run_id)
);
PRAGMA user_version = 1;
COMMIT;
