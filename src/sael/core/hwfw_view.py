"""Snapshot-pinned read view of declared HW/FW register comparisons."""

from sael.project.resources import RESOURCE_ROOT
import json
from pathlib import Path

from analysis_artifact import read_json
from hwfw_consistency import compare_registers, w1c_rmw_hazards, w1c_rmw_conditions
from sael.core.hwfw_access_conditions import compare_access_conditions


def analyze_model(model):
    if not isinstance(model, dict):
        raise ValueError("HW/FW model must be an object")
    findings = compare_registers(model.get("hw"), model.get("fw"))
    if "accesses" in model:
        findings.extend(compare_access_conditions(model["hw"], model["accesses"]))
    rmw = model.get("rmw")
    if rmw is not None:
        if (not isinstance(rmw, dict) or not isinstance(rmw.get("intended"), list) or
                any(not isinstance(name, str) for name in rmw["intended"])):
            raise ValueError("Invalid RMW declaration")
        fields = rmw.get("fields")
        if not isinstance(fields, list) or any(not isinstance(f, dict) or not isinstance(f.get("name"), str)
                                                for f in fields):
            raise ValueError("Invalid RMW fields")
        if "conditions" in rmw:
            conditions = rmw["conditions"]
            if not isinstance(conditions, dict):
                raise ValueError("Invalid RMW conditions")
            findings.extend(w1c_rmw_conditions(fields, rmw.get("old"), rmw.get("data"),
                conditions.get("intendedMask"), conditions.get("widthBits"), conditions.get("byteEnable"),
                conditions.get("accepted"), conditions.get("hwSetMask"), conditions.get("setPriority")))
        else:
            findings.extend(w1c_rmw_hazards(fields, rmw.get("old"), rmw.get("data"), set(rmw["intended"])))
    return findings


def fixture_view():
    path = RESOURCE_ROOT / "examples" / "hwfw_consistency" / "fixture.json"
    data = json.loads(path.read_text(encoding="utf8"))
    return dict(provenance=data["provenance"], fixtureId=data["id"],
                scenarios=[dict(id=m["id"], findings=analyze_model(m)) for m in data["scenarios"]])


def artifact_view(source, artifact):
    return dict(provenance=f"Registered artifact {artifact} · {source.hash}", fixtureId=None,
                scenarios=[dict(id=artifact, findings=analyze_model(read_json(source)))])
