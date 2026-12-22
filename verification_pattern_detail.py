"""FIFO detail example of docs/56 9.3: independent checkpoints and aggregate status."""

REPEAT_POLICIES = ("all", "first", "last")
_MISSING = object()

FULL_WRITE_ONLY = dict(
    id="PAT-FULL-WRITE", pre=dict(rst_n=1, occupancy=8, rd_en=0),
    stimulus=dict(signal="wr_en", value=1, edges=3), repeat=3,
    checkpoints=[
        dict(id="CP1", signal="wr_accept", phase="sample", expect=0),
        dict(id="CP2", signal="wr_ptr", phase="post", expect="hold"),
        dict(id="CP3", signal="occupancy", phase="post", expect=8),
        dict(id="CP4", signal="memory", phase="post", expect="unchanged")])
FULL_READ_WRITE = dict(
    id="PAT-FULL-RW", pre=dict(rst_n=1, occupancy=8, rd_en=1),
    stimulus=dict(signal="wr_en", value=1, edges=1), repeat=1,
    checkpoints=[
        dict(id="CP1", signal="wr_accept", phase="sample", expect=0),
        dict(id="CP2", signal="rd_accept", phase="sample", expect=1),
        dict(id="CP3", signal="occupancy", phase="post", expect=7)])


def _eval_one(cp, obs):
    """pass/fail/unknown for one observation; never guessed."""
    if obs is _MISSING or obs is None:
        return "unknown"
    expect = cp["expect"]
    if expect in ("hold", "unchanged"):
        if not isinstance(obs, dict) or "before" not in obs or "after" not in obs:
            return "unknown"
        return "pass" if obs["before"] == obs["after"] else "fail"
    if isinstance(obs, bool) or not isinstance(obs, int):
        return "unknown"
    return "pass" if obs == expect else "fail"


def evaluate_checkpoint(cp, pattern, observations, repeat_policy):
    """observations: {iteration(1-based): value}. Each checkpoint is judged alone."""
    if repeat_policy not in REPEAT_POLICIES:
        return dict(id=cp["id"], status="unknown", reason="repeat policy not specified",
                    evaluated=[])
    n = pattern["repeat"]
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return dict(id=cp["id"], status="unknown", reason="invalid repeat", evaluated=[])
    wanted = {"all": list(range(1, n + 1)), "first": [1], "last": [n]}[repeat_policy]
    results = [_eval_one(cp, observations.get(i, _MISSING)) for i in wanted]
    if "fail" in results:
        status = "fail"
    elif "unknown" in results:
        status = "unknown"
    else:
        status = "pass"
    return dict(id=cp["id"], status=status, evaluated=wanted,
                reason=None if status != "unknown" else "observation missing or malformed")


def evaluate_pattern(pattern, observations, repeat_policy=None, not_applicable=False):
    """observations: {checkpointId: {iteration: value}}; no PASS is carried between checkpoints."""
    if not pattern.get("checkpoints"):
        return dict(status="incomplete", checkpoints=[], reason="no checkpoints")
    results = [evaluate_checkpoint(cp, pattern, observations.get(cp["id"], {}), repeat_policy)
               for cp in pattern["checkpoints"]]
    states = {r["status"] for r in results}
    if "fail" in states:
        status = "fail"
    elif states == {"pass"}:
        status = "pass"
    elif not_applicable and states == {"unknown"} and not any(observations.values()):
        status = "NA"
    else:
        status = "incomplete"
    return dict(status=status, checkpoints=results, repeatPolicy=repeat_policy,
                repeatNote=None if repeat_policy in REPEAT_POLICIES else "repeat evaluation unspecified")
