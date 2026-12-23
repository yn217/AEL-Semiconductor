"""Isolated smoke tests for candidate DDL; no production DB or API is used."""
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
def load(conn, name):
    conn.executescript((ROOT / "contracts" / "db" / name).read_text(encoding="utf-8"))
def rejects(conn, sql, args=()):
    try:
        conn.execute(sql, args)
    except sqlite3.IntegrityError:
        return
    raise AssertionError("expected integrity error: " + sql)

idx = sqlite3.connect(":memory:", isolation_level=None)
load(idx, "index-v1.sql")
load(idx, "combination-index-candidate.sql")
assert idx.execute("PRAGMA user_version").fetchone() == (2,)
assert idx.execute("PRAGMA foreign_keys").fetchone() == (1,)
for snap in ("S1", "S2"):
    idx.execute("INSERT INTO snapshot VALUES (?,?,?,?,?,?,?,?,?,?)",
        (snap,"P","rev",0,"default","digest","parser",1,"time","ready"))
    idx.execute("INSERT INTO record VALUES (?,?,?,?,?,?,?,?)",
        (snap,"DT","DecisionTable","table",1,"digest","fixture","{}"))
    idx.execute("INSERT INTO comb_record VALUES (?,?,?,?,?,?)",
        (snap,"DT","DecisionTable",1,"digest","{}"))
    idx.execute("INSERT INTO comb_table VALUES (?,?)",(snap,"DT"))
rejects(idx,"INSERT INTO comb_case VALUES (?,?,?,?,?,?)",("S1","MISSING","C0","0","digest","{}"))
for n in ("10","9007199254740992","2"):
    idx.execute("INSERT INTO comb_case VALUES (?,?,?,?,?,?)",("S1","DT","C"+n,n,"digest","{}"))
assert [r[0] for r in idx.execute("SELECT ordinal FROM comb_case ORDER BY length(ordinal),ordinal")] == ["2","10","9007199254740992"]
rejects(idx,"INSERT INTO comb_case VALUES (?,?,?,?,?,?)",("S1","DT","C2","3","digest","{}"))
idx.execute("INSERT INTO comb_case VALUES (?,?,?,?,?,?)",("S2","DT","C2","2","digest","{}"))
assert idx.execute("SELECT count(*) FROM comb_case WHERE snapshot_id='S2'").fetchone() == (1,)
assert idx.execute("PRAGMA foreign_key_check").fetchall() == []
print("DB-C01/C02/C03/C04: PASS (DDL smoke)")

work = sqlite3.connect(":memory:", isolation_level=None)
load(work,"combination-work-state-candidate.sql")
assert work.execute("PRAGMA user_version").fetchone() == (1,)
work.execute("INSERT INTO exploration_run VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
    ("RUN","P","S1","default","PLAN",1,"digest",1,"running","120","0",0,"50","{}","time","time"))
# Insert and cursor update are enclosed in a single transaction.
item_sql = """INSERT INTO exploration_item
 (run_id,target_key,ordinal,status,revision,evaluation_status,diagnostic_json)
 VALUES (?,?,?,'queued',1,'not_evaluated','[]')"""
work.execute("BEGIN IMMEDIATE")
work.execute(item_sql,("RUN","T0","0"))
work.execute("ROLLBACK")
assert work.execute("SELECT count(*) FROM exploration_item").fetchone() == (0,)
assert work.execute("SELECT next_ordinal FROM exploration_run").fetchone() == ("0",)
work.execute("BEGIN IMMEDIATE")
work.execute(item_sql,("RUN","T0","0"))
work.execute("UPDATE exploration_run SET next_ordinal='1' WHERE run_id='RUN'")
work.execute("COMMIT")
assert work.execute("SELECT count(*) FROM exploration_item").fetchone() == (1,)
# Simulated lease reassignment: only current token may commit.
work.execute("UPDATE exploration_item SET status='running',lease_token='NEW',lease_until='later' WHERE run_id='RUN'")
old = work.execute("""UPDATE exploration_item SET status='proposed',lease_token=NULL,lease_until=NULL
 WHERE run_id='RUN' AND target_key='T0' AND status='running' AND lease_token='OLD'""")
assert old.rowcount == 0
assert work.execute("SELECT lease_token FROM exploration_item").fetchone() == ("NEW",)
rejects(work,"UPDATE exploration_item SET lease_token=NULL WHERE run_id='RUN'")
idx.close()
assert work.execute("SELECT count(*) FROM exploration_item").fetchone() == (1,)
assert work.execute("PRAGMA foreign_key_check").fetchall() == []
print("Q-C01: PASS (rollback smoke); Q-C02: PASS (token predicate only); DB-C05: isolated DB smoke")
print("Not an API, worker, recovery or product acceptance test.")
