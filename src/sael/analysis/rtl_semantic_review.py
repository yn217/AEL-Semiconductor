"""RTL/spec review state model (GUI-012): link, semantic, formal, execution and approval are independent."""

LINK_STATES = ("UNLINKED", "CANDIDATE", "LINKED", "STALE")
SEMANTIC_STATES = ("MATCH", "MISMATCH", "PARTIAL", "UNKNOWN")
HUMAN_ACTORS = ("human",)


class ReviewError(Exception):
    def __init__(self, code, message=""):
        super().__init__(code + (": " + message if message else ""))
        self.code = code


def new_record(requirement_id, rtl_digest, instance_path):
    return {"requirementId": requirement_id, "rtlDigest": rtl_digest, "instancePath": instance_path,
            "link": "UNLINKED", "semantic": "UNKNOWN", "formal": None, "execution": None,
            "approval": None, "aiSuggestions": [], "version": 0}


def _check(value, allowed, what):
    if value not in allowed:
        raise ReviewError("INVALID_" + what, str(value))


def set_link(rec, state, actor):
    _check(state, LINK_STATES, "LINK_STATE")
    if state == "LINKED" and actor not in HUMAN_ACTORS:
        raise ReviewError("LINK_APPROVAL_REQUIRES_HUMAN")
    rec = dict(rec, link=state)
    if state != "LINKED":
        rec.update(approval=None, semantic="UNKNOWN", formal=None, execution=None)
    return rec


def set_semantic(rec, state, actor):
    """Semantic judgement is separate from linking; LINKED never implies MATCH."""
    _check(state, SEMANTIC_STATES, "SEMANTIC_STATE")
    if actor not in HUMAN_ACTORS:
        raise ReviewError("SEMANTIC_JUDGEMENT_REQUIRES_HUMAN")
    if rec["link"] != "LINKED":
        raise ReviewError("NOT_LINKED", rec["link"])
    return dict(rec, semantic=state, approval={"by": actor, "semantic": state, "rtlDigest": rec["rtlDigest"]})


def add_ai_suggestion(rec, verdict):
    """AI agreement is recorded as a suggestion only; it never changes state or approval."""
    _check(verdict, SEMANTIC_STATES, "SEMANTIC_STATE")
    return dict(rec, aiSuggestions=rec["aiSuggestions"] + [{"verdict": verdict, "approved": False}])


def apply_rtl_revision(rec, new_digest):
    """A changed RTL digest invalidates the link and drops the old approval (no inheritance)."""
    if new_digest == rec["rtlDigest"]:
        return rec
    return dict(rec, rtlDigest=new_digest, link="STALE", semantic="UNKNOWN", approval=None,
                formal=None, execution=None, aiSuggestions=[])


def classify_missing(search):
    """Zero candidates only counts as 'not implemented' when the search completed over all files."""
    if not search.get("complete") or search.get("unanalyzedRanges"):
        return "NOT_SEARCHED"
    return "NO_CANDIDATE_IN_SEARCHED_SCOPE" if not search.get("candidates") else "HAS_CANDIDATE"


def save(store, rec, expected_version, idempotency_key):
    """CAS save with idempotency; store = {'records': {id: rec}, 'keys': {key: result}}."""
    keys = store.setdefault("keys", {})
    if idempotency_key in keys:
        prior = keys[idempotency_key]
        if (prior["requirementId"], prior["instancePath"]) != (rec["requirementId"], rec["instancePath"]):
            raise ReviewError("KEY_CONFLICT")
        return prior
    records = store.setdefault("records", {})
    cur = records.get(rec["requirementId"])
    cur_version = cur["version"] if cur else 0
    if cur_version != expected_version:
        raise ReviewError("VERSION_CONFLICT", "expected %d, actual %d" % (expected_version, cur_version))
    saved = dict(rec, version=cur_version + 1)
    records[rec["requirementId"]] = saved
    keys[idempotency_key] = saved
    return saved
