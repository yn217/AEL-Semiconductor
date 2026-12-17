-- Candidate overlay for a fresh, scoped work DB; not a live migration.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE UNIQUE INDEX work_request_effect_parent
 ON work_request(project_id,request_id,request_digest,run_id);
CREATE TABLE work_operation_receipt (
 project_id TEXT NOT NULL,
 operation_id TEXT NOT NULL CHECK(length(operation_id)>0),
 request_id TEXT NOT NULL,
 input_digest TEXT NOT NULL CHECK(length(input_digest)=64 AND input_digest NOT GLOB '*[^0-9a-f]*'),
 run_id TEXT NOT NULL,
 action TEXT NOT NULL CHECK(length(action)>0),
 lease_epoch INTEGER NOT NULL CHECK(typeof(lease_epoch)='integer' AND lease_epoch BETWEEN 1 AND 9007199254740991),
 applied_run_revision INTEGER NOT NULL CHECK(typeof(applied_run_revision)='integer' AND applied_run_revision BETWEEN 1 AND 9007199254740991),
 PRIMARY KEY(project_id,operation_id),
 UNIQUE(project_id,request_id),
 FOREIGN KEY(project_id,request_id,input_digest,run_id)
  REFERENCES work_request(project_id,request_id,request_digest,run_id)
) WITHOUT ROWID;
COMMIT;
