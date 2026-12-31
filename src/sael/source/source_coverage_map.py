"""Source Coverage Map display model (SEC-033, candidate spec; overlay only).

Pure functions: PDF locator transform, display-state classification and
parent aggregation. Counts come from the caller (SEC-025/032 contract);
nothing here derives a denominator or touches the source document.
"""

TARGET_TYPES = (
    "DOCUMENT PAGE CHAPTER SECTION PARAGRAPH SENTENCE CONDITION BULLET TABLE ROW CELL "
    "BLOCK_DIAGRAM DIAGRAM_ELEMENT TIMING_CHART WAVE_EVENT FSM EQUATION CODE FOOTNOTE UNPARSED"
).split()
assert len(TARGET_TYPES) == 20

# Structural parser kinds are mapped only when their meaning is explicit.
# A generic FIGURE cannot establish a circuit, timing chart or state machine.
STRUCTURE_TARGETS = {"LIST_ITEM": "BULLET", "TABLE_ROW": "ROW", "TABLE_CELL": "CELL",
                     "TIMING_DIAGRAM": "TIMING_CHART", "FSM_DIAGRAM": "FSM",
                     "CODE_BLOCK": "CODE", "NOTE": "FOOTNOTE", "UNKNOWN_REGION": "UNPARSED"}


def target_type(kind):
    return kind if kind in TARGET_TYPES else STRUCTURE_TARGETS.get(kind)

STATES = ("UNPARSED UNPROCESSED PARTIAL PROCESSED NO_REQUIREMENT_PENDING NOT_APPLICABLE_PENDING "
          "REVIEW_PENDING APPROVED UNCERTAIN CONFLICT_CANDIDATE GAP_CANDIDATE STALE UNKNOWN_LOCATION").split()
FIXED = "FIXED"
SEVERITY = ["UNKNOWN_LOCATION", "UNPARSED", "CONFLICT_CANDIDATE", "GAP_CANDIDATE", "STALE", "UNCERTAIN",
            "UNPROCESSED", "PARTIAL", "NO_REQUIREMENT_PENDING", "NOT_APPLICABLE_PENDING",
            "REVIEW_PENDING", "PROCESSED", "APPROVED"]


def page_matrix(page_box, rotation, zoom, dpr):
    """PDF user space (y up) -> viewport px (y down): x'=a*x+c*y+e, y'=b*x+d*y+f."""
    x0, y0, x1, y1 = page_box
    if x1 - x0 <= 0 or y1 - y0 <= 0 or zoom <= 0 or dpr <= 0 or rotation not in (0, 90, 180, 270):
        raise ValueError("invalid page box, rotation, zoom or dpr")
    s = zoom * dpr
    if rotation == 0:
        m = (1, 0, 0, -1, -x0, y1)
    elif rotation == 90:
        m = (0, 1, -1, 0, y1, -x0)
    elif rotation == 180:
        m = (-1, 0, 0, 1, x1, -y0)
    else:
        m = (0, -1, 1, 0, -y0, x1)
    return tuple(v * s for v in m)


def to_viewport(matrix, x, y):
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def from_viewport(matrix, px, py):
    a, b, c, d, e, f = matrix
    det = a * d - b * c
    px, py = px - e, py - f
    return ((d * px - c * py) / det, (-b * px + a * py) / det)


def bbox_to_viewport(matrix, bbox):
    p = [to_viewport(matrix, x, y) for x, y in ((bbox[0], bbox[1]), (bbox[2], bbox[3]))]
    return (min(p[0][0], p[1][0]), min(p[0][1], p[1][1]), max(p[0][0], p[1][0]), max(p[0][1], p[1][1]))


def classify(e):
    """Independent facts -> set of display states (never collapses them)."""
    if e.get("targetType") not in TARGET_TYPES:
        raise ValueError("unknown target type: %r" % (e.get("targetType"),))
    st = set()
    parsed = e.get("parsed", True)
    if not parsed:
        st.add("UNPARSED")
    if not e.get("regions"):
        st.add("UNKNOWN_LOCATION")
    exp, done = e.get("expectedCount"), e.get("processedCount", 0)
    approved = e.get("approvedCount", 0)
    if type(done) is not int or type(approved) is not int or done < 0 or approved < 0 or \
            exp is not None and (type(exp) is not int or exp < 0 or done > exp):
        raise ValueError("processedCount out of range")
    if approved > done:
        raise ValueError("approvedCount exceeds processedCount")
    if parsed:
        if exp is None or e.get("denominatorState", FIXED) != FIXED:
            st.add("UNCERTAIN")
        if not done:
            st.add("UNPROCESSED")
        elif exp is not None and done < exp:
            st.add("PARTIAL")
        elif exp is not None:
            st.add("PROCESSED")
    if (parsed and approved and exp is not None and approved == exp
            and e.get("denominatorState", FIXED) == FIXED and not e.get("stale")):
        st.add("APPROVED")
    elif done and e.get("reviewPending"):
        st.add("REVIEW_PENDING")
    if e.get("negative") in ("NO_REQUIREMENT_PENDING", "NOT_APPLICABLE_PENDING"):
        st.add(e["negative"])
    for flag, name in (("stale", "STALE"), ("conflict", "CONFLICT_CANDIDATE"), ("gap", "GAP_CANDIDATE")):
        if e.get(flag):
            st.add(name)
    return st


def worst(states):
    for s in SEVERITY:
        if s in states:
            return s
    return None


def aggregate(parent, children):
    """Parent display never hides children: counts and the worst state are explicit."""
    own = classify(parent)
    child_states = [classify(c) for c in children]
    union = set(own).union(*child_states) if child_states else set(own)
    open_states = {"UNPARSED", "UNPROCESSED", "PARTIAL", "UNCERTAIN", "UNKNOWN_LOCATION", "STALE",
                   "REVIEW_PENDING", "NO_REQUIREMENT_PENDING", "NOT_APPLICABLE_PENDING",
                   "CONFLICT_CANDIDATE", "GAP_CANDIDATE"}
    unresolved = sum(1 for s in child_states if s & open_states)
    clean = bool(child_states) and unresolved == 0 and not (own & open_states)
    return dict(states=sorted(union, key=STATES.index), worstState=worst(union),
                childCount=len(children), unresolvedChildCount=unresolved,
                allChildrenResolved=clean)


def check_snapshot(map_snapshot_id, revision_id, layers):
    """Reject mixing source revision / map snapshot across overlay layers."""
    for layer in layers:
        if layer.get("mapSnapshotId") != map_snapshot_id or layer.get("revisionId") != revision_id:
            raise ValueError("snapshot mix rejected: %r" % (layer.get("layerId"),))
    return True


def summarize_obligations(expected, processed, approved, denominator_state=FIXED):
    """30/18/12 -> 60% / 40%; no rate when the denominator is not fixed."""
    if not (0 <= approved <= processed <= expected):
        raise ValueError("require approved <= processed <= expected")
    fixed = denominator_state == FIXED and expected > 0
    return dict(expectedCount=expected, processedCount=processed, approvedCount=approved,
                denominatorState=denominator_state,
                processedRate=processed / expected if fixed else None,
                approvedRate=approved / expected if fixed else None,
                unprocessedCount=expected - processed)
