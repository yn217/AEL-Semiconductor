"""Scoped, deterministic review packs. Source file contents are excluded."""
import csv
from collections import Counter
from copy import deepcopy
import html
import io
import json
from pathlib import Path
import re

import coverage_report


def pack(model, requirement_ids, run_id=None):
    ids = sorted(set(requirement_ids))
    if not ids or len(ids) > 100:
        raise ValueError("Select 1..100 requirements")
    for rid in ids:
        if model.records.get(rid, {}).get("kind") != "Requirement":
            raise ValueError("Unknown requirement: " + rid)
    selected = set(ids)
    rows = coverage_report.report(model, run_id=run_id, requirement_ids=selected)["rows"]
    patterns = {pid for row in rows for pid in row["patternIds"]}
    # Include candidate patterns as well as approved ones.
    for pattern in model.by_kind["VerificationPattern"]:
        if model.profile in pattern["profiles"] and selected.intersection(pattern["requirements"]):
            patterns.add(pattern["id"])
    links = []
    owners = selected | patterns
    for trace in model.by_kind["Trace"]:
        if model.profile not in trace["scope"] or trace["from"]["id"] not in owners:
            continue
        review = model.reviews.get(trace["id"], {})
        anchors = []
        for ref in trace["anchors"]:
            anchor = model.records.get(ref["anchorId"], {})
            artifact = model.records.get(anchor.get("artifact"), {})
            anchors.append(dict(id=ref["anchorId"], role=ref["role"], path=artifact.get("path"),
                                span=anchor.get("snapshot", {}).get("span"),
                                resolved=ref["anchorId"] in model.resolved))
        links.append(dict(id=trace["id"], source=trace["from"], target=trace["to"],
                          relation=trace["relation"], rationale=trace["rationale"],
                          resolved=trace["id"] in model.valid_traces,
                          review=review.get("decision", "unreviewed"),
                          reviewReason=review.get("reason"), anchors=anchors))
    requirements = []
    for rid in ids:
        r = model.records[rid]
        item = {key: r[key] for key in ("id", "title", "revision", "statement", "acceptance")}
        review = model.reviews.get(rid, {})
        item["review"] = review.get("decision", "unreviewed")
        item["reviewReason"] = review.get("reason")
        requirements.append(item)
    unresolved = sorted([("requirement", r["id"]) for r in requirements if r["review"] != "approved"] +
                        [("trace", l["id"]) for l in links if not l["resolved"] or l["review"] != "approved"] +
                        [("verification", "/".join(str(row[k]) for k in ("requirementId", "acceptanceId", "obligationId")))
                         for row in rows if row["applicability"] == "applicable" and
                         (not row["evaluated"] or not row["passed"])])
    return deepcopy(dict(schemaVersion=1, snapshotId=model.snapshot_id, profileId=model.profile,
                runId=run_id,
                scope=dict(selectionMode="explicit_selection", requirementIds=ids,
                           requirementRevisions={r["id"]: r["revision"] for r in requirements}),
                unresolved=[dict(kind=k, id=i) for k, i in unresolved],
                exportStatus="generated", approvalStatus="not_approved_by_export",
                requirements=requirements, links=sorted(links, key=lambda x: x["id"]),
                verification=rows, functionalCoverage=list(coverage_report.measurements(model, selected, run_id)),
                sourceContentsIncluded=False))


def render(data, kind):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)
    if kind == "json":
        return raw + "\n"
    if kind == "html":
        esc = lambda value: html.escape(str(value))
        parts = ["<!doctype html><html lang=\"ja\"><meta charset=\"utf-8\"><title>SAEL review</title>",
                 "<h1>SAEL レビュー</h1>", "<p>Snapshot: " + esc(data["snapshotId"]) +
                 " · Profile: " + esc(data["profileId"]) + "</p>"]
        for req in data["requirements"]:
            parts.append("<h2>" + esc(req["id"] + " · " + req["title"]) + "</h2><p>" +
                         esc(req["statement"]) + "</p><p>" + esc(req["review"]) + "</p><ul>")
            for ac in req["acceptance"]:
                parts.append("<li>" + esc(ac["id"] + " · " + ac["expected"]) + "</li>")
            parts.append("</ul>")
        parts.append("<h2>関連リンク</h2><ul>")
        for link in data["links"]:
            parts.append("<li>" + esc(" · ".join([link["id"], link["source"]["id"], link["relation"],
                                                link["target"]["id"], link["review"], link["rationale"]])) + "</li>")
        parts.append("</ul><h2>検証状態</h2><pre>" + esc(json.dumps(data["verification"], ensure_ascii=False, indent=2)) +
                     "</pre><h2>実測カバレッジ</h2><pre>" +
                     esc(json.dumps(data["functionalCoverage"], ensure_ascii=False, indent=2)) +
                     "</pre><details><summary>詳細データ</summary><pre>" + esc(raw) + "</pre></details></html>\n")
        return "".join(parts)
    if kind == "markdown":
        def md(value):
            value = html.escape(str(value)).replace("\n", " ")
            return re.sub(r"([\\`*_{}\[\]()#+.!|>-])", r"\\\1", value)
        lines = ["# SAEL レビュー", "", "Snapshot: " + data["snapshotId"],
                 "Profile: " + md(data["profileId"]), ""]
        for req in data["requirements"]:
            lines += ["## " + md(req["id"] + " · " + req["title"]), "",
                      md(req["statement"]), "", "Review: " + md(req["review"]), ""]
            lines += ["- " + md(ac["id"] + " · " + ac["expected"]) for ac in req["acceptance"]]
            lines.append("")
        lines += ["## 関連リンク", ""]
        for link in data["links"]:
            lines.append("- " + md(" · ".join([link["id"], link["source"]["id"], link["relation"],
                                               link["target"]["id"], link["review"], link["rationale"]])))
        lines += ["", "## 検証状態", ""]
        for row in data["verification"]:
            lines.append("- " + md(" · ".join(str(row[key]) for key in
                ("requirementId", "acceptanceId", "obligationId", "applicability", "passed"))))
        lines += ["", "## 実測カバレッジ", ""]
        for row in data["functionalCoverage"]:
            lines.append("- " + md(" · ".join(str(row[key]) for key in
                ("requirementId", "metric", "covered", "total", "runId"))))
        return "\n".join(lines) + "\n"
    if kind == "csv":
        out = io.StringIO(newline="")
        raw_writer = csv.writer(out)
        class StatusWriter:
            def __init__(self):
                self.header = True
            def writerow(self, values):
                extra = (["exportStatus", "approvalStatus"] if self.header else
                         [data["exportStatus"], data["approvalStatus"]])
                self.header = False
                raw_writer.writerow([*values, *extra])
        writer = StatusWriter()
        writer.writerow(["snapshotId", "profileId", "recordType", "requirementId", "acceptanceId", "obligationId",
                         "applicability", "plan", "implementation", "evaluated", "passed", "reasons",
                         "traceId", "sourceId", "targetId", "relation", "review", "rationale",
                         "runId", "metric", "covered", "total", "coverageArtifactId", "revision"])
        def safe(value):
            value = str(value if value is not None else "")
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
        for req in data["requirements"]:
            writer.writerow(map(safe, [data["snapshotId"], data["profileId"], "requirement", req["id"]] +
                                [""] * 12 + [req["review"]] + [""] * 6 + [req["revision"]]))
        for row in data["verification"]:
            writer.writerow(map(safe, [data["snapshotId"], data["profileId"], "verification", row["requirementId"],
                row["acceptanceId"], row["obligationId"], row["applicability"], row["plan"],
                row["implementation"], row["evaluated"], row["passed"], ",".join(row["reasons"])] + [""] * 12))
        for link in data["links"]:
            writer.writerow(map(safe, [data["snapshotId"], data["profileId"], "trace"] + [""] * 9 +
                [link["id"], link["source"]["id"], link["target"]["id"], link["relation"],
                 link["review"], link["rationale"]] + [""] * 6))
        for row in data["functionalCoverage"]:
            writer.writerow(map(safe, [data["snapshotId"], data["profileId"], "coverage",
                                       row["requirementId"]] + [""] * 14 +
                                      [row["runId"], row["metric"], row["covered"], row["total"],
                                       row["artifactId"], ""]))
        for item in data["unresolved"]:
            row = [""] * 24
            row[0:3] = [data["snapshotId"], data["profileId"], "unresolved"]
            row[3 if item["kind"] == "requirement" else 12] = item["id"]
            row[11] = item["kind"]
            writer.writerow(map(safe, row))
        return out.getvalue()
    raise ValueError("Unknown export format")


def reconcile(json_text, csv_text):
    data = json.loads(json_text)
    expected = {
        "requirement": {r["id"] for r in data["requirements"]},
        "trace": {l["id"] for l in data["links"]},
        "verification": {r["requirementId"] + "/" + str(r["obligationId"]) for r in data["verification"]},
        "coverage": {r["requirementId"] + "/" + str(r["metric"]) for r in data["functionalCoverage"]},
        "unresolved": {r["kind"] + "/" + r["id"] for r in data["unresolved"]},
    }
    actual = {kind: set() for kind in expected}
    wrong_versions = 0
    wrong_revisions = []
    unknown_types = set()
    revisions = {r["id"]: str(r["revision"]) for r in data["requirements"]}
    for row in csv.DictReader(io.StringIO(csv_text, newline="")):
        if row.get("snapshotId") != data["snapshotId"] or row.get("profileId") != data["profileId"]:
            wrong_versions += 1
        kind = row.get("recordType")
        if kind not in expected:
            unknown_types.add(kind or "<missing>")
            continue
        if kind == "requirement":
            rid = row.get("requirementId")
            actual[kind].add(rid)
            if rid in revisions and row.get("revision") != revisions[rid]:
                wrong_revisions.append(rid)
        elif kind == "trace":
            actual[kind].add(row["traceId"])
        elif kind == "verification":
            actual[kind].add(row["requirementId"] + "/" + row["obligationId"])
        elif kind == "coverage":
            actual[kind].add(row["requirementId"] + "/" + row["metric"])
        elif kind == "unresolved":
            actual[kind].add(row["reasons"] + "/" + (row["requirementId"] or row["traceId"]))
    diff = {k: dict(missingInCsv=sorted(expected[k] - actual[k]), extraInCsv=sorted(actual[k] - expected[k]))
            for k in expected if expected[k] != actual[k]}
    if wrong_versions:
        diff["version"] = dict(mismatchedRows=wrong_versions)
    if wrong_revisions:
        diff["revision"] = dict(requirementIds=sorted(set(wrong_revisions)))
    if unknown_types:
        diff["recordType"] = dict(unsupported=sorted(unknown_types))
    # Compare complete rows as a multiset as well as IDs. This preserves
    # duplicate counts and catches changes to review, run, status and reasons.
    expected_csv = list(csv.reader(io.StringIO(render(data, "csv"), newline="")))
    actual_csv = list(csv.reader(io.StringIO(csv_text, newline="")))
    if not actual_csv or actual_csv[0] != expected_csv[0]:
        diff["columns"] = dict(mismatch=True)
    else:
        expected_rows = Counter(map(tuple, expected_csv[1:]))
        actual_rows = Counter(map(tuple, actual_csv[1:]))
        if expected_rows != actual_rows:
            diff["rows"] = dict(missing=sum((expected_rows - actual_rows).values()),
                                extra=sum((actual_rows - expected_rows).values()))
    return dict(match=not diff, differences=diff, exportStatus=data.get("exportStatus"),
                approvalStatus=data.get("approvalStatus"))


def write(path, data, kind):
    text = render(data, kind)
    with Path(path).open("x", encoding="utf8", newline="") as stream:
        stream.write(text)
