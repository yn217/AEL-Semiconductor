"""Isolated docs/73 source records for the browser acceptance harness."""
import json
import sys

from sael.analysis.fsm_view_model import read_view


def fixture(snapshot, profile):
    common = dict(snapshotId=snapshot, profileId=profile)
    records = [
        dict(common, kind="Fsm", id="FSM-A", stateRefs=["S0", "S1"],
             transitionRefs=["T1", "T2", "T3", "T4"],
             resetRule=dict(status="defined", stateRef="S0")),
        dict(common, kind="State", id="S0", label="IDLE", sourceAnchors=["A1"]),
        dict(common, kind="State", id="S1", label="RUN"),
        dict(common, kind="Transition", id="T1", fromRef="S0", toRef="S1",
             guardRef="start", event="start", priority=dict(status="defined", value=1),
             priorityAnchors=["A2"], sourceAnchors=["A2"]),
        dict(common, kind="Transition", id="T2", fromRef="S0", toRef="S1",
             guardRef="start && !reset", event="start"),
        dict(common, kind="Transition", id="T3", fromRef="S1", toRef="S1",
             guardRef="busy", event="busy"),
        dict(common, kind="Transition", id="T4", fromRef="S1", toRef="S0",
             guardRef="done", event="done"),
    ]
    return read_view(snapshot, profile, records)


if __name__ == "__main__":
    print(json.dumps(fixture(*json.loads(sys.argv[1]))))
