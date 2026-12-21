"""Serve an isolated long-line fixture for linked-column UI checks."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree, ignore_patterns
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with TemporaryDirectory(prefix="sael-long-column-") as tmp:
        project = Path(tmp) / "fifo"
        copytree(serve.PROJECT, project, ignore=ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))
        rtl = project / "rtl/sync_fifo.sv"
        text = rtl.read_text(encoding="utf8")
        statement = "rd_data <= mem[rd_ptr];"
        selected = "/*" + "界😀" * 5000 + "*/ " + statement
        assert text.count(statement) == 1
        rtl.write_text(text.replace(statement, selected), encoding="utf8")
        digest = sha256(rtl.read_bytes()).hexdigest()
        artifact = project / ".sael/artifacts/ART-RTL.json"
        record = json.loads(artifact.read_text(encoding="utf8"))
        record["contentHash"] = digest
        artifact.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
        for path in (project / ".sael/anchors").glob("*.json"):
            record = json.loads(path.read_text(encoding="utf8"))
            if record.get("artifact") != "ART-RTL":
                continue
            record["snapshot"]["contentHash"] = digest
            if record["id"] == "ANC-RTL-RD-DATA":
                record["snapshot"]["span"].update(startColumn=9, endColumn=9 + len(selected))
                record["locator"]["textHash"] = sha256(selected.encode()).hexdigest()
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 8773), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            print("READY http://127.0.0.1:8773/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
