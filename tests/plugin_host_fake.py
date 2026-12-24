"""Run: python tests/plugin_host_fake.py  (EXT-150-B host vs bundled fake plugin)."""
import hashlib
import platform
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import plugin_host as h  # noqa: E402

FIX = ROOT / "tests/fixtures/fake_plugin"
ENTRY = FIX / "fake_plugin.py"
M = h.fixture_manifest(ENTRY)


def run(mode, **kw):
    return h.run_plugin(M, FIX, "fake.echo", {"mode": mode}, **kw)


def snapshot():
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.rglob("*")
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts}


def main():
    before = snapshot()
    results = {}
    r = run("ok")
    assert r["status"] == "ok" and r["result"]["items"] == [1, 2, 3], r
    results["ok"] = r["status"]
    expect = {"crash": "crashed", "partial_then_crash": "crashed", "partial_exit0": "invalid_response",
              "bad_json": "invalid_response", "wrong_id": "invalid_response", "trailing_junk": "invalid_response",
              "error_response": "plugin_error", "huge": "oversize"}
    for mode, st in expect.items():
        r = run(mode)
        assert r["status"] == st and r["result"] is None, (mode, r)
        results[mode] = r["status"]
    assert "crashing" in run("crash")["stderr"]
    r = run("hang", timeout_s=0.5)
    assert r["status"] == "timeout" and r["result"] is None, r
    results["hang"] = r["status"]
    assert run("ok", max_response_bytes=10)["status"] == "oversize"
    run("write_file")  # plugin cwd is a temp dir; repo must stay unchanged

    assert h.run_plugin(M, FIX, "other.cap")["status"] == "rejected"
    bad = dict(M, digest="0" * 64)
    assert h.run_plugin(bad, FIX, "fake.echo")["status"] == "rejected"
    outside = Path(tempfile.mkdtemp()) / "evil.py"
    outside.write_text("print(1)")
    assert h.run_plugin(h.fixture_manifest(outside), FIX, "fake.echo")["status"] == "rejected"
    assert h.run_plugin(dict(M, entry="../plugin_host.py"), FIX, "fake.echo")["status"] == "rejected"
    assert h.run_plugin({}, FIX, "fake.echo")["status"] == "rejected"

    assert snapshot() == before, "repository files changed"
    print("python", platform.python_version(), platform.system(), "fixture", M["id"], M["version"], M["digest"][:12])
    print(results)
    print("PASS")
    return {"issue": 281, "item": "EXT-150-B", "command": "python tests/plugin_host_fake.py",
            "python": platform.python_version(), "os": platform.system() + " " + platform.release(),
            "fixture": {"id": M["id"], "version": M["version"], "entry": "tests/fixtures/fake_plugin/fake_plugin.py",
                        "sha256": M["digest"]},
            "results": results, "rejections": ["undeclared capability", "digest mismatch", "entry outside root",
                                               "entry path traversal", "empty manifest"],
            "repositoryUnchanged": True, "outcome": "PASS",
            "scope": "bundled fake plugin only; no production or external plugin was run"}


if __name__ == "__main__":
    record = main()
    if len(sys.argv) == 3 and sys.argv[1] == "--out":
        import json
        Path(sys.argv[2]).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
