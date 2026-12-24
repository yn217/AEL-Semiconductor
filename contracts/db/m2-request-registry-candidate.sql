-- v0.99c candidate only. Create in a separate empty local database.
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
BEGIN;
CREATE TABLE request_registry_meta (
 registry_format TEXT PRIMARY KEY CHECK(registry_format='sael-request-registry-candidate-1')
);
INSERT INTO request_registry_meta VALUES('sael-request-registry-candidate-1');
CREATE TABLE request_reservation (
 project_id TEXT NOT NULL CHECK(length(project_id)>0),
 request_id TEXT NOT NULL CHECK(length(request_id)>0),
 operation_id TEXT NOT NULL CHECK(length(operation_id)>0),
 actor_ref TEXT NOT NULL CHECK(length(actor_ref)>0),
 action TEXT NOT NULL CHECK(length(action)>0),
 input_digest TEXT NOT NULL CHECK(length(input_digest)=64 AND input_digest NOT GLOB '*[^0-9a-f]*'),
 base_head TEXT CHECK(base_head IS NULL OR length(base_head)>0),
 policy_revision TEXT NOT NULL CHECK(length(policy_revision)>0),
 lease_epoch INTEGER NOT NULL CHECK(typeof(lease_epoch)='integer' AND lease_epoch BETWEEN 1 AND 9007199254740991),
 state TEXT NOT NULL CHECK(state IN
 ('reserved','intent_durable','effect_pending','effect_observed','committed','rejected','failed','recovery_required')),
 result_ref TEXT CHECK(result_ref IS NULL OR length(result_ref)>0),
 retired INTEGER NOT NULL DEFAULT 0 CHECK(retired IN (0,1)),
 PRIMARY KEY(project_id,request_id),
 UNIQUE(project_id,operation_id),
 CHECK((retired=0 AND (
   (state IN ('effect_observed','committed') AND result_ref IS NOT NULL)
   OR (state NOT IN ('effect_observed','committed') AND result_ref IS NULL)
 )) OR (retired=1 AND state IN ('committed','rejected','failed') AND result_ref IS NULL))
) WITHOUT ROWID;
CREATE TRIGGER request_reservation_identity_fixed BEFORE UPDATE ON request_reservation
WHEN OLD.project_id IS NOT NEW.project_id OR OLD.request_id IS NOT NEW.request_id
 OR OLD.operation_id IS NOT NEW.operation_id OR OLD.actor_ref IS NOT NEW.actor_ref
 OR OLD.action IS NOT NEW.action OR OLD.input_digest IS NOT NEW.input_digest
 OR OLD.base_head IS NOT NEW.base_head OR OLD.policy_revision IS NOT NEW.policy_revision
 OR NEW.lease_epoch < OLD.lease_epoch OR OLD.retired=1
BEGIN
 SELECT RAISE(ABORT,'registry identity or epoch is immutable');
END;
CREATE TRIGGER request_reservation_no_delete BEFORE DELETE ON request_reservation
BEGIN
 SELECT RAISE(ABORT,'keep request identity tombstone');
END;
-- Caller MUST use ordinary INSERT (never REPLACE); re-read on UNIQUE conflict.
-- Set recursive_triggers as well if a host may issue conflict-replacing SQL.
PRAGMA user_version = 1;
COMMIT;
