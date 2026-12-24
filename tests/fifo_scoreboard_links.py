"""Register reviewable links to the copied FIFO scoreboard in a simulation project."""
import hashlib
import json
import re


# Each observable points to an actual check in Bench::step, shared by all cases.
# The scenario-to-check association remains a draft for timing/meaning review.
CHECKS = {
    "accept": ('check(bool(dut.wr_accept) == wa && bool(dut.rd_accept) == ra,', ("wr_accept", "rd_accept")),
    "pointer": ('check(DUT_INTERNAL(wr_ptr) == wp && DUT_INTERNAL(rd_ptr) == rp,', ("wr_ptr", "rd_ptr")),
    "memory": ('check(uint32_t(DUT_INTERNAL(mem)[i]) == (wa && i == old_wp ? value : memory[i]),', ("mem",)),
    "occupancy": ('check(DUT_INTERNAL(occupancy) == queue.size(),', ("occupancy",)),
    "response": ('check(bool(dut.rd_valid) == valid && uint32_t(dut.rd_data) == data,', ("rd_valid", "rd_data")),
    "flags": ('check(bool(dut.full) == (queue.size() == 8) && bool(dut.empty) == queue.empty(), "post flags");', ("full", "empty")),
}


def register_links(project, patterns, *, reproduce=False):
    source = (project / "verif/fifo_verilator.cpp").read_bytes()
    source_text = source.decode("utf8").replace("\r\n", "\n")
    lines = source_text.splitlines()
    digest = hashlib.sha256(source).hexdigest()
    common = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fifo-simulation")

    def write(folder, record):
        path = project / ".sael" / folder / (record["id"] + ".json")
        encoded = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        try:
            with path.open("x", encoding="utf8") as stream:
                stream.write(encoded)
        except FileExistsError:
            try:
                existing = json.loads(path.read_text(encoding="utf8"))
            except (ValueError, OSError):
                raise FileExistsError("Existing FIFO draft: " + str(path)) from None
            without_revision = lambda item: {k: v for k, v in item.items() if k != "revision"}
            if (not isinstance(existing, dict) or "revision" not in existing
                    or without_revision(existing) != without_revision(record)):
                raise FileExistsError("Existing FIFO draft differs: " + str(path))
            # Historical runs use revision 1 of generated records. Only an
            # equivalent draft in an isolated copy may be normalized.
            if reproduce and existing["revision"] != record["revision"]:
                path.write_text(encoded, encoding="utf8")

    by_signal = {}
    for name, (needle, signals) in CHECKS.items():
        matches = [(i, line) for i, line in enumerate(lines, 1) if needle in line]
        if len(matches) != 1:
            raise ValueError("Scoreboard check changed or ambiguous: " + name)
        number, text = matches[0]
        aid = "ANC-SB-" + name.upper()
        write("anchors", dict(common, kind="Anchor", id=aid, title=aid,
            artifact="ART-FIFO-SCOREBOARD", anchorKind="range",
            locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
            snapshot=dict(contentHash=digest, span=dict(startLine=number, startColumn=1,
                endLine=number, endColumn=len(text)+1))))
        for signal in signals:
            by_signal[signal] = aid

    for pattern in patterns:
        pid = pattern["id"]
        matches = list(re.finditer(re.escape('b.begin("' + pid + '")') + r".*?b\.pass\(\);", source_text, re.S))
        if len(matches) != 1 or len(pattern["stimulus"]) != 1:
            raise ValueError("Scoreboard scenario changed or ambiguous: " + pid)
        match = matches[0]
        before, selected = source_text[:match.start()], match.group()
        first = before.count("\n") + 1
        column = len(before.rsplit("\n", 1)[-1]) + 1
        last = first + selected.count("\n")
        end_column = (len(selected.rsplit("\n", 1)[-1]) + 1 if last != first else column + len(selected))
        aid = "ANC-SB-ST-" + pid.removeprefix("VP-")
        write("anchors", dict(common, kind="Anchor", id=aid, title=aid,
            artifact="ART-FIFO-SCOREBOARD", anchorKind="range",
            locator=dict(type="range", textHash=hashlib.sha256(selected.encode()).hexdigest()),
            snapshot=dict(contentHash=digest, span=dict(startLine=first, startColumn=column,
                endLine=last, endColumn=end_column))))
        tid = "TR-ST-SB-" + pid.removeprefix("VP-")
        write("traces", dict(common, kind="Trace", id=tid, title=tid,
            **{"from": dict(id=pid, fieldId=pattern["stimulus"][0]["id"])},
            relation="realized_by", to=dict(id="ART-FIFO-SCOREBOARD"),
            anchors=[dict(anchorId=aid, role="stimulus", order=0)], role="stimulus",
            rationale="Scenario sequence; stimulus timing requires review.",
            scope=["default"], origin="imported"))
        for cp in pattern["expected"]:
            unknown = set(cp["observables"]) - by_signal.keys()
            if unknown:
                raise ValueError("Unmapped scoreboard observables: " + ", ".join(sorted(unknown)))
            anchors = list(dict.fromkeys(by_signal[s] for s in cp["observables"]))
            tid = "TR-SB-" + pid.removeprefix("VP-") + "-" + cp["id"]
            write("traces", dict(common, kind="Trace", id=tid, title=tid,
                **{"from": dict(id=pid, fieldId=cp["id"])},
                relation="observed_by", to=dict(id="ART-FIFO-SCOREBOARD"),
                anchors=[dict(anchorId=aid, role="check", order=i) for i, aid in enumerate(anchors)],
                role="check", rationale="Shared cycle scoreboard check for " + pid +
                "; checkpoint timing and applicability require review.",
                scope=["default"], origin="imported"))
