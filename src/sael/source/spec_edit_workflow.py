"""GUI-007 requirement edit workflow model (ED-T13..T15,T16,T21..T25,T28..T31). Pure logic; no I/O."""
import itertools
import re

ENTRIES = ("new_ip", "add_requirement", "edit_requirement", "resolve_open_item", "upstream_change")
KINDS = ("REQ", "ACCEPT")
VALUE_KINDS = ("blank", "undefined", "dont_care", "value", "not_applicable")
STATES = ("unedited", "editing", "validating", "saving", "draft_saved", "conflict", "failed", "review_requested")
_FORBIDDEN = {"REQ": ("expected", "verdict"), "ACCEPT": ("effects",)}
_TOKEN = re.compile(r"\s*(&&|\|\||!|\(|\)|[A-Za-z_]\w*)")


def diag(code, path, message):
    return {"code": code, "path": path, "message": message}


def value(kind, v=None):
    """Blank, undefined, don't-care, 0 and not-applicable are distinct; only 'value' carries data."""
    if kind not in VALUE_KINDS:
        raise ValueError(f"unknown value kind: {kind}")
    if (kind == "value") != (v is not None):
        raise ValueError("only kind 'value' carries a payload")
    return {"kind": kind, "value": v}


def check_entry(entry, ctx):
    out = []
    if entry not in ENTRIES:
        return [diag("unknown_entry", "entry", "entry not defined")]
    for f in ("project", "snapshot", "profile", "instance"):
        if not ctx.get(f):
            out.append(diag("context_missing", f, "required context missing"))
    if not ctx.get("canEdit"):
        out.append(diag("read_only", "canEdit", "no edit permission; external source is read-only"))
    if entry == "new_ip" and not ctx.get("scope"):
        out.append(diag("scope_required", "scope", "target function and scope required"))
    return out


def check_requirement(req):
    out = []
    kind = req.get("kind")
    if kind not in KINDS:
        return [diag("unknown_kind", "kind", "kind must be REQ or ACCEPT")]
    for f in ("id", "title", "anchor"):
        if not req.get(f):
            out.append(diag("missing_field", f, "required field missing"))
    for f in _FORBIDDEN[kind]:
        if f in req:
            out.append(diag("kind_mixed", f, f"{f} is not allowed on {kind}"))
    for k, v in req.get("values", {}).items():
        if not isinstance(v, dict) or v.get("kind") not in VALUE_KINDS:
            out.append(diag("value_kind", f"values.{k}", "value kind must be explicit"))
    return out


def parse_condition(expr):
    """Parse '!a && (b || c)' into a nested tuple AST; raises ValueError on bad syntax."""
    toks, pos = [], 0
    while pos < len(expr.rstrip()):
        m = _TOKEN.match(expr, pos)
        if not m:
            raise ValueError(f"bad token at {pos}")
        toks.append(m.group(1))
        pos = m.end()
    i = [0]

    def peek():
        return toks[i[0]] if i[0] < len(toks) else None

    def take():
        i[0] += 1
        return toks[i[0] - 1]

    def atom():
        t = peek()
        if t == "!":
            take()
            return ("not", atom())
        if t == "(":
            take()
            n = orx()
            if peek() != ")":
                raise ValueError("missing )")
            take()
            return n
        if t and re.match(r"[A-Za-z_]", t):
            return ("sig", take())
        raise ValueError("operand expected")

    def andx():
        n = atom()
        while peek() == "&&":
            take()
            n = ("and", n, atom())
        return n

    def orx():
        n = andx()
        while peek() == "||":
            take()
            n = ("or", n, andx())
        return n

    ast = orx()
    if peek() is not None:
        raise ValueError("trailing tokens")
    return ast


def _ev(n, env):
    t = n[0]
    if t == "sig":
        return env[n[1]]
    if t == "not":
        return not _ev(n[1], env)
    a, b = _ev(n[1], env), _ev(n[2], env)
    return (a and b) if t == "and" else (a or b)


def combination_preview(expr, signals, effect):
    """All 2^n rows. Unmatched rows are 'unspecified'; the opposite effect is never inferred."""
    ast = parse_condition(expr)
    used = {t for t in re.findall(r"[A-Za-z_]\w*", expr)}
    missing = sorted(used - set(signals))
    if missing:
        raise ValueError(f"undeclared signals: {missing}")
    rows = []
    for bits in itertools.product((0, 1), repeat=len(signals)):
        env = dict(zip(signals, bits))
        hit = bool(_ev(ast, env))
        rows.append({"inputs": env, "matched": hit,
                     "behavior": {"state": "specified", "effect": effect} if hit else {"state": "unspecified"}})
    return rows


class EditSession:
    def __init__(self, base_revision, text=""):
        self.base_revision = base_revision
        self.text = text
        self.saved_text = text
        self.state = "unedited"
        self.undo_stack, self.redo_stack = [], []
        self.draft = None
        self._receipts = {}
        self.approved = False

    def edit(self, text):
        if text == self.text:
            return
        self.undo_stack.append(self.text)
        self.redo_stack.clear()
        self.text = text
        self.state = "editing"

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.text)
            self.text = self.undo_stack.pop()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.text)
            self.text = self.redo_stack.pop()

    @property
    def unsaved(self):
        return self.text != self.saved_text

    def autosave(self):
        self.draft = self.text
        return {"target": "draft", "approved": False, "published": False}

    def save(self, key, store_revision):
        """CAS save with idempotency key. Conflict keeps the local draft and offers both sides."""
        if key in self._receipts:
            return self._receipts[key]
        if store_revision != self.base_revision:
            self.state = "conflict"
            self.draft = self.text
            res = {"ok": False, "code": "conflict", "mine": self.text, "base": self.base_revision,
                   "current": store_revision}
        else:
            self.base_revision += 1
            self.saved_text = self.text
            self.state = "draft_saved"
            res = {"ok": True, "revision": self.base_revision, "approved": False}
        self._receipts[key] = res
        return res

    def request_review(self):
        if self.unsaved or self.state != "draft_saved":
            return {"ok": False, "code": "unsaved_or_not_draft_saved"}
        self.state = "review_requested"
        return {"ok": True, "approved": False, "targetRevision": self.base_revision}


def handle_key(event, composing):
    """Shortcuts never fire during IME composition."""
    if composing or event.get("isComposing") or event.get("key") == "Process":
        return None
    return {"ctrl+s": "save", "alt+down": "next", "alt+up": "prev"}.get(
        ("ctrl+" if event.get("ctrl") else "alt+" if event.get("alt") else "") + event.get("key", "").lower().replace("arrow", ""))


def delete_impact(req_id, references):
    """Preview only; deletion needs confirmation when something still references the requirement."""
    refs = [r for r in references if r.get("to") == req_id]
    return {"referencedBy": [r["from"] for r in refs], "needsConfirm": bool(refs)}


def apply_ai_candidate(candidate, session, accepted_indexes, sending_allowed=True):
    """AI output is a candidate: partial adoption yields draft text; stale or unauthorized results are refused."""
    if not sending_allowed:
        return {"ok": False, "code": "send_denied", "manualEditOk": True}
    if candidate["targetRevision"] != session.base_revision:
        return {"ok": False, "code": "stale_candidate", "stealFocus": False}
    parts = [p for i, p in enumerate(candidate["parts"]) if i in set(accepted_indexes)]
    if parts:
        session.edit(session.text + "".join(parts))
    return {"ok": True, "adopted": len(parts), "status": "draft", "approved": False, "stealFocus": False}


def paste_preview(raw):
    """Keeps the original text and proposes a table conversion without replacing it."""
    rows = [ln.split("\t") for ln in raw.splitlines() if ln.strip()]
    table = rows if len(rows) > 1 and all(len(r) == len(rows[0]) > 1 for r in rows) else None
    return {"original": raw, "tableCandidate": table, "applied": False}
