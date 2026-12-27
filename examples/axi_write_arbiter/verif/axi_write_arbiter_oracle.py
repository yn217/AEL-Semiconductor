"""Independent ledger oracle for the AXI write arbiter (REM-037, spec: REQ-AWA-001..007).

Built only from specs/axi_write_arbiter.md. It never reads RTL state names or
registers: it keeps its own ledger (owner, accepted AW payload, accepted W
count, round-robin pointer) and compares the externally observed handshakes
of each edge, taken at the pre-edge sample, against what the spec requires.
Environment violations (LEN/LAST, BID) are reported on a separate axis; recovery
is TBD in the spec, so checking stops for that transaction rather than inventing one.
"""


def edge(**kw):
    """One sampled edge. Per-initiator fields are 2-element lists."""
    e = {"rst_n": 1, "s_awvalid": [0, 0], "s_awready": [0, 0],
         "s_aw": [None, None],
         "m_awvalid": 0, "m_awready": 0, "m_aw": None,
         "s_wvalid": [0, 0], "s_wready": [0, 0], "s_w": [None, None],
         "m_wvalid": 0, "m_wready": 0, "m_w": None,
         "m_bvalid": 0, "m_bid": 0, "m_bresp": 0, "s_bid": 0, "s_bresp": 0, "s_bvalid": [0, 0], "s_bready": [0, 0],
         "m_bready": 0}
    e.update(kw)
    return e


class Oracle:
    def __init__(self):
        self.results = []
        self.violations = []
        self.phase, self.owner, self.payload = "IDLE", None, None
        self.beats, self.ptr, self.stopped = 0, 0, False
        self.w_stall, self.b_stall = None, None

    def _chk(self, cyc, cp, refs, expected, actual):
        self.results.append({"checkpointId": cp, "requirementRefs": refs, "cycle": cyc,
                             "expected": expected, "actual": actual,
                             "status": "pass" if expected == actual else "fail"})

    def _env(self, cyc, reason):
        self.violations.append({"cycle": cyc, "reason": reason})
        self.stopped = True

    def run(self, events):
        for cyc, e in enumerate(events):
            self.step(cyc, e)
        return self.results

    def step(self, cyc, e):
        c = self._chk
        if not e["rst_n"]:
            keys = ("s_awready", "m_awvalid", "s_wready", "m_wvalid", "s_bvalid", "m_bready")
            c(cyc, "reset-handshakes-held-off", ["REQ-AWA-007"],
              {"s_awready": [0, 0], "m_awvalid": 0, "s_wready": [0, 0], "m_wvalid": 0,
               "s_bvalid": [0, 0], "m_bready": 0}, {k: e[k] for k in keys})
            self.phase, self.owner, self.payload = "IDLE", None, None
            self.beats, self.ptr, self.stopped = 0, 0, False
            self.w_stall, self.b_stall = None, None
            return
        if self.stopped:
            return
        zero2 = [0, 0]
        if self.phase == "IDLE":
            req = e["s_awvalid"]
            grant = None
            if any(req):
                grant = self.ptr if req[self.ptr] else 1 - self.ptr
            exp = zero2 if grant is None else [int(i == grant) for i in (0, 1)]
            c(cyc, "aw-grant-round-robin", ["REQ-AWA-001"], exp, e["s_awready"])
            c(cyc, "idle-no-other-channel", ["REQ-AWA-003", "REQ-AWA-005"],
              {"m_awvalid": 0, "s_wready": zero2, "s_bvalid": zero2, "m_bready": 0},
              {"m_awvalid": e["m_awvalid"], "s_wready": e["s_wready"],
               "s_bvalid": e["s_bvalid"], "m_bready": e["m_bready"]})
            if grant is not None:
                # The ledger follows the spec's grant, never the DUT's observed accept.
                self.owner, self.payload = grant, e["s_aw"][grant]
                self.phase = "AW"
        elif self.phase == "AW":
            c(cyc, "aw-held-to-target", ["REQ-AWA-002"],
              {"m_awvalid": 1, "m_aw": self.payload, "s_awready": zero2},
              {"m_awvalid": e["m_awvalid"], "m_aw": e["m_aw"], "s_awready": e["s_awready"]})
            c(cyc, "no-w-before-target-aw", ["REQ-AWA-003"],
              {"s_wready": zero2, "m_wvalid": 0},
              {"s_wready": e["s_wready"], "m_wvalid": e["m_wvalid"]})
            if e["m_awready"]:
                self.phase, self.beats = "W", 0
        elif self.phase == "W":
            o = self.owner
            if self.w_stall is not None and e["s_wvalid"][o] and e["s_w"][o] == self.w_stall:
                c(cyc, "w-stall-hold", ["REQ-AWA-004"], {"m_wvalid": 1, "m_w": self.w_stall},
                  {"m_wvalid": e["m_wvalid"], "m_w": e["m_w"]})
            self.w_stall = e["s_w"][o] if e["s_wvalid"][o] and not e["m_wready"] else None
            exp_ready = [0, 0]
            exp_ready[o] = e["m_wready"]
            c(cyc, "w-ready-owner-only", ["REQ-AWA-003"], exp_ready, e["s_wready"])
            c(cyc, "w-forward-owner", ["REQ-AWA-003"],
              {"m_wvalid": e["s_wvalid"][o], "m_w": e["s_w"][o] if e["s_wvalid"][o] else None},
              {"m_wvalid": e["m_wvalid"], "m_w": e["m_w"] if e["m_wvalid"] else None})
            c(cyc, "w-phase-no-b-or-aw", ["REQ-AWA-005", "REQ-AWA-001"],
              {"s_awready": zero2, "s_bvalid": zero2, "m_bready": 0},
              {"s_awready": e["s_awready"], "s_bvalid": e["s_bvalid"], "m_bready": e["m_bready"]})
            if e["s_wvalid"][o] and e["m_wready"]:
                last_exp = int(self.beats == int(self.payload["len"]))
                if int(e["s_w"][o]["last"]) != last_exp:
                    self._env(cyc, "WLAST inconsistent with AWLEN")
                    return
                self.beats += 1
                if last_exp:
                    self.phase = "B"
        elif self.phase == "B":
            o = self.owner
            if self.b_stall is not None:
                hold = [0, 0]
                hold[o] = 1
                c(cyc, "b-stall-hold", ["REQ-AWA-005"], {"s_bvalid": hold, "m_bid": self.b_stall},
                  {"s_bvalid": e["s_bvalid"], "m_bid": e["m_bid"]})
            self.b_stall = e["m_bid"] if e["m_bvalid"] and not e["s_bready"][o] else None
            exp_bv = [0, 0]
            exp_bv[o] = e["m_bvalid"]
            c(cyc, "b-routed-to-owner", ["REQ-AWA-005"],
              {"s_bvalid": exp_bv, "m_bready": e["s_bready"][o]},
              {"s_bvalid": e["s_bvalid"], "m_bready": e["m_bready"]})
            if e["m_bvalid"]:
                c(cyc, "b-response-payload", ["REQ-AWA-005"],
                  {"id": e["m_bid"], "resp": e["m_bresp"]},
                  {"id": e["s_bid"], "resp": e["s_bresp"]})
            c(cyc, "next-aw-refused-until-b", ["REQ-AWA-005", "REQ-AWA-001"],
              {"s_awready": zero2, "s_wready": zero2},
              {"s_awready": e["s_awready"], "s_wready": e["s_wready"]})
            if e["m_bvalid"] and e["s_bready"][o]:
                if int(e["m_bid"]) != int(self.payload["id"]):
                    self._env(cyc, "BID differs from accepted AWID")
                    return
                self.ptr = 1 - o
                self.phase, self.owner, self.payload = "IDLE", None, None
