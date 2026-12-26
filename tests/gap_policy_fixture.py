import json


def install_gap_policy(root):
    folder = root / ".sael"
    folder.mkdir(exist_ok=True)
    (folder / "human-review-policy.json").write_text(json.dumps({
        "revision": "test", "actors": {"reviewer": ["gap-reviewer"]},
        "families": {"GAP": {"roles": ["gap-reviewer"], "actions": [
            "confirm", "reject", "request_input", "reassess", "accept_risk", "reopen",
            "awaiting_change", "draft_ready", "recheck", "resolve"]}}
    }), encoding="utf8")
