"""Abstract NoC credit/packet-lock oracle derived from noc_credit.md only (per-VC ledger, owner)."""

C = 4
VCS = 2


def new_state():
    return {"credit": [C] * VCS, "owner": None}


def credit_step(pre, vc, send, ret):
    """Return (post, violation) per the section-4 table; no saturation hiding."""
    if send and pre == 0:
        return pre, "send_without_credit"
    if ret and not send and pre == C:
        return pre, "return_overflow"
    return pre - send + ret, None


def step(pre, send=None, ret=None):
    """One edge. send=(input, vc, kind) accepted flit; ret=vc returned.

    A head/single needs no owner; a body/tail must come from the owner.
    """
    post = {"credit": list(pre["credit"]), "owner": pre["owner"]}
    viol = []
    for vc in range(VCS):
        s = 1 if send and send[1] == vc else 0
        r = 1 if ret == vc else 0
        post["credit"][vc], v = credit_step(pre["credit"][vc], vc, s, r)
        if v:
            viol.append((vc, v))
    if send:
        inp, vc, k = send
        if pre["owner"] is None:
            if k not in ("head", "single"):
                viol.append((vc, "body_tail_without_owner"))
            elif k == "head":
                post["owner"] = (inp, vc)
        elif pre["owner"] != (inp, vc) or k in ("head", "single"):
            viol.append((vc, "interleave"))
        elif k == "tail":
            post["owner"] = None
    return post, viol
