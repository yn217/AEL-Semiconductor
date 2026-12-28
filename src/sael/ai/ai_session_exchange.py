"""Local file exchange for resumable AI sessions. Never launches a provider."""
import json

from ai_task_planner import digest
from security_confidentiality import check_relative_path, open_checked

CAPABILITIES = ("interactive", "nonInteractive", "fileRead", "fileWrite", "structuredOutput", "resume",
                "cancel", "parallelism", "contextBudget", "outputBudget", "usageVisibility", "networkPolicy")


def profiles():
    return [dict(providerId=name, adapterRevision="exchange-1", executionMode="MANUAL_FILE",
                 capabilities={k: "UNKNOWN" for k in CAPABILITIES},
                 exchangeContract="JSONL",
                 verifiedAt=None, documentationRef=doc, automaticExecution=False)
            for name, doc in (
                ("codex", "https://developers.openai.com/codex/noninteractive/"),
                ("claude-code", "https://code.claude.com/docs/en/headless"),
                ("manual", None))]


def path_for(root, identity, suffix):
    if not isinstance(identity, str) or len(identity) != 64 or any(c not in "0123456789abcdef" for c in identity):
        raise ValueError("invalid exchange identity")
    return check_relative_path(root, ".sael/exchange/" + identity + suffix)


def export(root, package):
    body = dict(package)
    expected = body.pop("packageDigest", None)
    if expected != digest(body) or not body.get("attempt") or not body.get("generation"):
        raise ValueError("current leased package required")
    path = path_for(root, expected, ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
    try:
        with path.open("xb") as f: f.write(raw)
    except FileExistsError:
        if path.read_bytes() != raw: raise ValueError("exchange file changed")
    return dict(packageDigest=expected, file=".sael/exchange/" + path.name, bytes=len(raw),
                externalSent=False)


def read_result(root, identity, current_package):
    if current_package.get("packageDigest") != identity:
        raise ValueError("exchange package is stale")
    body = dict(current_package)
    if body.pop("packageDigest", None) != digest(body):
        raise ValueError("exchange package digest invalid")
    path = path_for(root, identity, ".result.jsonl")
    if not path.exists(): raise ValueError("result file unavailable")
    from ai_structured_output import Policy
    maximum = Policy().max_total_bytes
    with open_checked(root, ".sael/exchange/" + path.name) as f: raw = f.read(maximum + 1)
    if len(raw) > maximum: raise ValueError("result exceeds contract limit")
    return dict(attempt=current_package["attempt"], generation=current_package["generation"],
                raw=raw.decode("utf-8"), format="jsonl")
