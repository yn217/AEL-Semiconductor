"""Fake plugin fixture for EXT-150-B host tests. Speaks one JSON-RPC 2.0 request over stdio."""
import json
import sys
import time


def main():
    req = json.loads(sys.stdin.readline())
    mode = (req.get("params") or {}).get("mode", "ok")
    rid = req.get("id")
    ok = json.dumps({"jsonrpc": "2.0", "id": rid, "result": {"echo": req.get("method"), "items": [1, 2, 3]}})
    if mode == "ok":
        sys.stdout.write(ok + "\n")
    elif mode == "crash":
        sys.stderr.write("fake plugin crashing\n")
        sys.exit(3)
    elif mode == "partial_then_crash":
        sys.stdout.write(ok[: len(ok) // 2])
        sys.stdout.flush()
        sys.exit(4)
    elif mode == "partial_exit0":
        sys.stdout.write(ok[: len(ok) // 2])
    elif mode == "hang":
        sys.stdout.write(ok[: len(ok) // 2])
        sys.stdout.flush()
        time.sleep(60)
    elif mode == "huge":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": "x" * 200000}) + "\n")
    elif mode == "bad_json":
        sys.stdout.write("not json\n")
    elif mode == "error_response":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "boom"}}) + "\n")
    elif mode == "wrong_id":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": "other", "result": {}}) + "\n")
    elif mode == "trailing_junk":
        sys.stdout.write(ok + "\njunk\n")
    elif mode == "write_file":
        with open("plugin_side_effect.txt", "w") as f:
            f.write("x")
        sys.stdout.write(ok + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
