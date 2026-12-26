"""Extract review candidates from pinned GUI issue bodies.

Default checks local files only. --fetch explicitly contacts GitHub via gh.
Candidates preserve source text and require independent interpretation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "tests/contracts/gui-issue-sources.json"
CANDIDATES = ROOT / "tests/contracts/gui-issue-review-candidates.json"
REPO = "yn217/AEL--Semiconductor"
ISSUES = tuple(range(643, 671))
NORMATIVE = re.compile(r"禁止|必須|保持|区別|未実行|未確認|未解析|しない|しなければ|可能|表示|記録|確認|する")
LIST = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
SEPARATOR = re.compile(r"^[\s|:\-]+$")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fetch():
    fields = "number title body updatedAt url"
    aliases = " ".join(f"i{n}:issue(number:{n}){{{fields}}}" for n in ISSUES)
    query = 'query { repository(owner:"yn217",name:"AEL--Semiconductor") {' + aliases + "} }"
    proc = subprocess.run(["gh", "api", "graphql", "--input", "-"],
                          input=json.dumps({"query": query}), capture_output=True,
                          text=True, encoding="utf-8", check=True, cwd=ROOT)
    response = json.loads(proc.stdout)
    if response.get("errors"):
        raise ValueError("GitHub GraphQL returned errors")
    return [response["data"]["repository"][f"i{n}"] for n in ISSUES]


def extract(records):
    if len(records) != len(ISSUES):
        raise ValueError("incomplete issue source set")
    candidates = []
    revisions = []
    for number, record in zip(ISSUES, records):
        match = re.match(r"^\[GUI-(\d{3})\]", record["title"])
        if record["number"] != number or not match or int(match[1]) != number - 642:
            raise ValueError(f"unexpected issue identity: {number}")
        body = record["body"]
        digest = sha(body)
        issue = f"GUI-{number - 642:03d}"
        revisions.append(dict(specIssueId=issue, number=number, bodyDigest=digest,
                              updatedAt=record["updatedAt"], url=record["url"]))
        lines = body.splitlines()
        fenced = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith((chr(96) * 3, "~~~")):
                fenced = not fenced
                continue
            if fenced or not stripped or stripped.startswith("#"):
                continue
            parts = []
            if stripped.startswith("|") and not SEPARATOR.fullmatch(stripped):
                # Exclude table headings by checking the following separator.
                if i + 1 < len(lines) and SEPARATOR.fullmatch(lines[i + 1].strip()):
                    continue
                parts.append(("table-row", stripped))
            elif not stripped.startswith("|"):
                text = LIST.sub("", stripped)
                # Preserve exact sentences. A line without punctuation stays intact.
                for sentence in re.findall(r"[^。]+。|[^。]+$", text):
                    sentence = sentence.strip()
                    if NORMATIVE.search(sentence) and not sentence.startswith((">", "`")):
                        parts.append(("rule-candidate", sentence))
            for j, (kind, text) in enumerate(parts):
                candidates.append(dict(candidateId=f"{issue}-L{i+1}-{j+1}-{sha(text)[:10]}",
                    specIssueId=issue, issueNumber=number, sourceUrl=record["url"],
                    sourceLine=i+1, sourceText=text, sourceKind=kind, revisionDigest=digest,
                    reviewState="PROPOSED", interpretation="REVIEW_REQUIRED"))
    return dict(schemaVersion=1, provisional=True, complete=False, executed=False,
                scope="Heuristic extraction of explicit sentences and table rows; review and split compound rules.",
                unreviewed=["semantic equivalence", "individual expectations", "exceptions and performance",
                            "applicability and severity", "test mapping and evidence", "GUI-030 migration"],
                sourceRevisions=revisions, candidates=candidates)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fetch", action="store_true", help="fetch and replace pinned issue sources and candidates")
    group.add_argument("--build", action="store_true", help="rebuild candidates from local sources")
    args = parser.parse_args()
    if args.fetch:
        records = fetch()
        result = extract(records)
        write_json(SOURCES, records)
        write_json(CANDIDATES, result)
    elif args.build:
        result = extract(json.loads(SOURCES.read_text(encoding="utf-8")))
        write_json(CANDIDATES, result)
    else:
        result = extract(json.loads(SOURCES.read_text(encoding="utf-8")))
        if result != json.loads(CANDIDATES.read_text(encoding="utf-8")):
            raise SystemExit("candidate inventory differs; inspect before rebuilding")
    print(f"{len(result['candidates'])} review candidates; completeness unverified")


if __name__ == "__main__":
    main()
