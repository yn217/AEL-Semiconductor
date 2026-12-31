"""Read-only, snapshot-pinned MCP stdio server for a local SAEL project."""
import argparse
from bisect import bisect_left
from collections import defaultdict
import json
import sys

import model_loader
from source_index import Changed, PAGE
from .external_integration import artifact_version_matches

VERSION = "2025-06-18"
MAX_MESSAGE = 1024 * 1024


def schema(properties, required=()):
    return dict(type="object", properties=properties, required=list(required),
                additionalProperties=False)


STRING = {"type": "string", "minLength": 1, "maxLength": 256}
TOOLS = {
    "project_info": ("Pinned project snapshot and profile", schema({})),
    "find_records": ("Find records by case-insensitive ID prefix",
                     schema({"prefix": STRING, "offset": {"type": "integer", "minimum": 0},
                             "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, ["prefix"])),
    "get_record": ("Read a registered specification or artifact record",
                   schema({"id": STRING}, ["id"])),
    "list_links": ("Page trace links incident to a record in this profile",
                   schema({"id": STRING, "offset": {"type": "integer", "minimum": 0},
                           "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, ["id"])),
    "read_source": ("Read a bounded line window of a registered artifact",
                    schema({"artifactId": STRING, "first": {"type": "integer", "minimum": 1},
                            "count": {"type": "integer", "minimum": 1, "maximum": PAGE}},
                           ["artifactId", "first", "count"])),
    "verify_selection": ("Verify a pinned selection and resolve supported SVG elements read-only; echo correlation metadata for loop prevention",
                         schema({"messageId": STRING, "correlationToken": STRING, "snapshotId": STRING,
                                 "profileId": STRING, "selectionKind": STRING,
                                 "originClientId": STRING, "originPaneId": STRING, "cause": STRING,
                                 "selectionPayload": {"type": "object"},
                                 "artifactRef": schema({"artifactId": STRING, "revisionDigest": STRING,
                                                        "toolId": STRING, "profileId": STRING, "kind": STRING},
                                                       ["artifactId", "revisionDigest"])},
                                ["messageId", "correlationToken", "snapshotId", "profileId",
                                 "selectionKind", "artifactRef"])),
    "reference_scoreboard_view": ("Read-only docs/64 reference model judgement pinned to this snapshot and profile; nothing is run",
                                  schema({"model": {"type": "object"}, "rtlDigests": {"type": "array"},
                                          "evidence": {"type": "array"},
                                          "runner": {"type": ["object", "null"]}}, ["model"])),
}
SELECTION_KINDS = {"instance", "port", "net", "signal_slice", "time_range", "diagram_element"}


class Server:
    def __init__(self, model):
        self.model = model
        self.ids = sorted((rid.casefold(), rid) for rid in model.records)
        self.seen_tokens = set()
        self.links = defaultdict(list)
        for trace in model.by_kind["Trace"]:
            if model.profile not in trace["scope"]:
                continue
            for rid in {trace["from"]["id"], trace["to"]["id"]}:
                self.links[rid].append(trace)

    def call(self, name, args):
        from jsonschema import Draft202012Validator
        if name not in TOOLS:
            raise ValueError("Unknown tool")
        if not Draft202012Validator(TOOLS[name][1]).is_valid(args):
            raise ValueError("Invalid tool arguments")
        m = self.model
        if name == "project_info":
            return dict(projectId=m.config["projectId"], snapshotId=m.snapshot_id, profileId=m.profile,
                        capabilityManifest=dict(contractVersion="external-selection-1", locality="local",
                                                readCapabilities=["project_info", "read_source", "verify_selection"],
                                                selectionKinds=["diagram_element"], writeCapabilities=[],
                                                limitations=["Read-only; other selection kinds require an approved mapping."]))
        if name == "find_records":
            prefix = args["prefix"].casefold()
            start = bisect_left(self.ids, (prefix, ""))
            stop = bisect_left(self.ids, (prefix + chr(0x10ffff), ""))
            offset, limit = args.get("offset", 0), args.get("limit", 50)
            total = stop - start
            ids = self.ids[start + min(offset, total):start + min(offset + limit, total)]
            end = min(offset + limit, total)
            return dict(records=[{k: m.records[rid].get(k) for k in ("id", "kind", "title")}
                                 for _, rid in ids], total=total,
                        nextOffset=end if end < total else None)
        if name == "get_record":
            record = m.records.get(args["id"])
            if record is None:
                raise ValueError("Unknown record")
            return record
        if name == "list_links":
            rid = args["id"]
            if rid not in m.records:
                raise ValueError("Unknown record")
            links = self.links.get(rid, [])
            offset, limit = args.get("offset", 0), args.get("limit", 50)
            end = min(offset + limit, len(links))
            return dict(links=links[offset:end], total=len(links), nextOffset=end if end < len(links) else None)
        if name == "verify_selection":
            return self.verify(args)
        if name == "reference_scoreboard_view":
            import reference_scoreboard
            return reference_scoreboard.view(args["model"], args.get("rtlDigests", []), args.get("evidence", []),
                                             args.get("runner"), m.snapshot_id, m.profile)
        aid = args["artifactId"]
        source = m.sources.get(aid)
        if source is None:
            raise ValueError("Artifact unavailable in this profile")
        lines = source.read(args["first"], args["count"])
        return dict(artifactId=aid, hash=source.hash, first=args["first"], lines=lines, totalLines=source.lines)

    def verify(self, args):
        m = self.model
        ref = dict(args["artifactRef"])
        ref.setdefault("profileId", args["profileId"])
        if args["snapshotId"] != m.snapshot_id or args["profileId"] != m.profile:
            state, reason = "stale", "snapshot or profile differs from the pinned one"
        elif args["correlationToken"] in self.seen_tokens:
            state, reason = "ignored", "correlation token already processed"
        elif args.get("cause") == "programmatic":
            state, reason = "ignored", "programmatic selection is not a new user event"
        elif args.get("cause", "user") != "user":
            state, reason = "unsupported", "unknown selection cause"
        elif args["selectionKind"] not in SELECTION_KINDS:
            state, reason = "unsupported", "unknown selectionKind"
        elif ref["artifactId"] not in m.sources:
            state, reason = "missing", "artifact unavailable in this profile"
        elif ref["artifactId"] in m.stale:
            state, reason = "stale", "artifact source changed"
        elif not artifact_version_matches(ref, m.profile, m.sources[ref["artifactId"]].hash):
            state, reason = "stale", "artifact digest or profile differs"
        else:
            state, reason = "unsupported", "version verified; no approved payload mapping exists"
            payload = args.get("selectionPayload") or {}
            aid = ref["artifactId"]
            view = m.records.get(aid, {}).get("diagramView")
            if args["selectionKind"] == "diagram_element" and isinstance(view, dict):
                from sael.source import diagram
                eid = payload.get("elementId")
                if isinstance(eid, str) and eid and payload.get("viewId") == view.get("viewId"):
                    target = diagram.target(m, aid, eid)
                    pins = ('revision', 'contentHash', 'snapshotId', 'profileId', 'contractVersion')
                    if not all(k in payload for k in pins):
                        state, reason = 'unsupported', 'version verified; complete diagram target pins required'
                        self.seen_tokens.add(args['correlationToken'])
                        return self._selection_result(args, state, reason)
                    target.update({k: payload[k] for k in pins})
                    result = diagram.resolve_targets(m, aid, [target])
                    if result["resolved"]:
                        state, reason = "resolved", "version verified; registered SVG element resolved read-only"
                        selection = result["resolved"][0]
                    elif result["missing"]:
                        state, reason = "missing", "version verified; element absent from registered SVG"
                    else:
                        state, reason = "stale", "diagram target version differs"
        if state != "ignored" and args.get("cause", "user") == "user":
            self.seen_tokens.add(args["correlationToken"])
        return self._selection_result(args, state, reason, selection if state == 'resolved' else None)

    @staticmethod
    def _selection_result(args, state, reason, selection=None):
        result = dict(messageId=args["messageId"], correlationToken=args['correlationToken'],
                      cause='programmatic', state=state, reason=reason,
                      versionVerified=reason.startswith("version verified"))
        if state == "resolved":
            result["selection"] = selection
        return result

    def handle(self, message):
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return error(None, -32600, "Invalid request")
        if "id" not in message:
            return None
        rid, method = message["id"], message["method"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            return error(rid, -32602, "Invalid params")
        if method == "initialize":
            requested = params.get("protocolVersion")
            result = dict(protocolVersion=requested if requested in (VERSION, "2025-03-26", "2024-11-05") else VERSION,
                          capabilities={"tools": {}}, serverInfo={"name": "sael", "version": "1.0"})
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [dict(name=name, description=desc, inputSchema=spec,
                                     annotations={"readOnlyHint": True})
                                for name, (desc, spec) in TOOLS.items()]}
        elif method == "tools/call":
            try:
                value = self.call(params.get("name"), params.get("arguments", {}))
                result = {"content": [{"type": "text", "text": json.dumps(
                    {"snapshotId": self.model.snapshot_id, "data": value}, ensure_ascii=False)}]}
            except (ValueError, Changed, OSError, TypeError):
                result = {"isError": True, "content": [{"type": "text",
                    "text": "Invalid request or source changed. Restart the server for a new snapshot."}]}
        else:
            return error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def run(server, incoming, outgoing):
    while True:
        line = incoming.readline(MAX_MESSAGE + 1)
        if not line:
            return
        if len(line) > MAX_MESSAGE:
            outgoing.write(json.dumps(error(None, -32700, "Message too large")) + "\n")
            outgoing.flush()
            return
        try:
            response = server.handle(json.loads(line))
        except (ValueError, UnicodeError):
            response = error(None, -32700, "Parse error")
        if response is not None:
            outgoing.write(json.dumps(response, ensure_ascii=True) + "\n")
            outgoing.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    if model.fatal:
        parser.error("Invalid project; run sael check")
    # Use UTF-8 even when the Windows console code page differs.
    import io
    incoming = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    outgoing = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", write_through=True)
    run(Server(model), incoming, outgoing)


if __name__ == "__main__":
    main()
