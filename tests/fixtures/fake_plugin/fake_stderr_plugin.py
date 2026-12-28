"""Fake plugin fixture for EXT-150-B: writes 1 MiB to stderr before a normal JSON-RPC response."""
import json
import sys


def main():
    req = json.loads(sys.stdin.readline())
    sys.stderr.write("x" * (1024 * 1024))
    sys.stderr.flush()
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": {"echo": req.get("method")}}) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
