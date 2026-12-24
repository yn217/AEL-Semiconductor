"""Isolated v0.96 contract test; no HTTP server, database, UI or provider."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))

base = load("contracts/api/openapi.json")
candidate = load("contracts/api/combination-openapi-candidate.json")
catalog = load("tests/contracts/m2-error-catalog.json")
vectors = load("tests/contracts/m2-error-ui-vectors.json")
rules = {r["code"]:r for r in catalog["rules"]}
assert len(rules) == len(catalog["rules"])
assert base["components"]["schemas"]["Error"] == candidate["components"]["schemas"]["Error"]
assert base["components"]["schemas"]["Diagnostic"] == candidate["components"]["schemas"]["Diagnostic"]
for path, value in base["paths"].items():
    assert candidate["paths"][path] == value

def map_error(endpoint, method, code):
    legacy = endpoint in base["paths"] and method in base["paths"][endpoint]
    operation = (base if legacy else candidate)["paths"][endpoint][method]
    allowed = operation["responses"]
    if code == "target_hidden" or (code == "action_forbidden" and "403" not in allowed):
        code = "target_missing"
    r = rules.get(code, rules["internal_failure"])
    status = r["baseStatus"] if legacy else r["m2Status"]
    assert str(status) in allowed
    assert allowed[str(status)]["content"]["application/json"]["schema"] == {"$ref":"#/components/schemas/Error"}
    return {
        "status":status, "code":r["code"], "action":r["action"],
        "retryable":r["retryable"] and method == "get",
    }

def display_state(input):
    if not input["match"]:
        return "discarded"
    if not input["authorized"]:
        return "unavailable"
    if input["availability"] != "ready":
        return input["availability"]
    if input["complete"] is not True:
        return "partial"
    return "empty" if input["count"] == 0 else "ready"

for case in vectors["cases"]:
    actual = map_error(case["endpoint"],case["method"],case["code"])
    assert actual == case["expected"], (case["id"],actual,case["expected"])
for case in vectors["states"]:
    actual = display_state(case["input"])
    assert actual == case["expected"], (case["id"],actual,case["expected"])

# Exhaustive operation x catalog check, not merely representative vectors.
count = 0
for path, item in candidate["paths"].items():
    for method, op in item.items():
        if "responses" not in op:
            continue
        for code in rules:
            result = map_error(path,method,code)
            assert str(result["status"]) in op["responses"]
            assert method == "get" or not result["retryable"]
            count += 1

print(f"{len(vectors['cases'])} mapping vectors, {len(vectors['states'])} UI vectors, {count} operation/catalog mappings passed")
