"""Abstract L2 MSHR oracle derived from l2_mshr.md only (line->entry map, waiter FIFO, sent flag)."""
import copy

ENTRIES = 4
MAX_WAITERS = 2


def new_state():
    return [{"st": "FREE", "line": None, "w": [], "sent": False} for _ in range(ENTRIES)]


def step(pre, req=None, refill=None, resp_entry=None, mem_accept=None):
    """One edge. All decisions use `pre`; returns (post, result).

    req=(line, id); refill=entry index; resp_entry=entry whose head waiter is
    accepted this edge; mem_accept=entry whose memory command is accepted.
    """
    post = copy.deepcopy(pre)
    res = {"req": None, "violations": []}
    if req is not None:
        line, rid = req
        same = [i for i, e in enumerate(pre) if e["st"] != "FREE" and e["line"] == line]
        if same:
            i = same[0]
            if pre[i]["st"] == "WAIT_REFILL" and len(pre[i]["w"]) < MAX_WAITERS:
                post[i]["w"].append(rid)
                res["req"] = ("merge", i)
            else:
                res["req"] = ("stall", None)
        else:
            free = [i for i, e in enumerate(pre) if e["st"] == "FREE"]
            if free:
                i = free[0]
                post[i] = {"st": "WAIT_REFILL", "line": line, "w": [rid], "sent": False}
                res["req"] = ("alloc", i)
            else:
                res["req"] = ("stall", None)
    if mem_accept is not None:
        if pre[mem_accept]["st"] == "WAIT_REFILL" and not pre[mem_accept]["sent"]:
            post[mem_accept]["sent"] = True
        else:
            res["violations"].append("mem_accept_invalid")
    if refill is not None:
        e = pre[refill]
        if e["st"] == "WAIT_REFILL" and e["sent"]:
            post[refill]["st"] = "RESPOND"
        else:
            res["violations"].append("refill_unknown_or_duplicate")
    if resp_entry is not None:
        e = pre[resp_entry]
        if e["st"] == "RESPOND":
            res["resp"] = (resp_entry, e["w"][0])
            post[resp_entry]["w"] = e["w"][1:]
            if not post[resp_entry]["w"]:
                post[resp_entry] = {"st": "FREE", "line": None, "w": [], "sent": False}
        else:
            res["violations"].append("resp_from_non_respond")
    return post, res
