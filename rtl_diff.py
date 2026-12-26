"""Candidate-only SystemVerilog syntax changes between Git and a snapshot."""
from collections import Counter, defaultdict
from comparison_cache import ComparisonCache, PagedResults, check_cancel

import source_diff
import sv_adapter

KINDS = frozenset("""ContinuousAssign AssignmentExpression NonblockingAssignmentExpression
ConditionalPredicate ParameterDeclaration DataDeclaration NetDeclaration ImplicitAnsiPort
ExplicitAnsiPort HierarchicalInstance PropertyDeclaration""".split())
_cache = ComparisonCache()


def compare_nodes(before, after, cancel=None):
    groups = []
    for index in (before, after):
        grouped = defaultdict(list)
        for node in index.nodes if index is not None else ():
            check_cancel(cancel)
            loc = node["locator"]
            if loc["nodeKind"] in KINDS:
                grouped[(loc["symbol"], loc["nodeKind"])].append(node)
        groups.append(grouped)
    left, right = groups
    result = []
    for key in sorted(left.keys() | right.keys()):
        check_cancel(cancel)
        old, new = left[key], right[key]
        # Unchanged tokens may move. Match their fingerprints as a multiset.
        remaining = Counter(n["locator"]["normalizedFingerprint"] for n in new)
        unmatched_old = []
        for node in old:
            fp = node["locator"]["normalizedFingerprint"]
            if remaining[fp]:
                remaining[fp] -= 1
            else:
                unmatched_old.append(node)
        unmatched_new = []
        for node in new:
            fp = node["locator"]["normalizedFingerprint"]
            if remaining[fp]:
                unmatched_new.append(node)
                remaining[fp] -= 1
        if not unmatched_old and not unmatched_new:
            continue
        def public(node):
            return dict(span=node["span"], fingerprint=node["locator"]["normalizedFingerprint"])
        if len(unmatched_old) <= 1 and len(unmatched_new) <= 1:
            result.append(dict(symbol=key[0], nodeKind=key[1],
                               kind="replace" if unmatched_old and unmatched_new else
                                    "remove" if unmatched_old else "add",
                               old=[public(n) for n in unmatched_old],
                               new=[public(n) for n in unmatched_new]))
        else:
            result.append(dict(symbol=key[0], nodeKind=key[1], kind="ambiguous",
                               old=[public(n) for n in unmatched_old[:8]],
                               new=[public(n) for n in unmatched_new[:8]],
                               oldCount=len(unmatched_old), newCount=len(unmatched_new)))
    return result


def compare_partitioned(before, after, cancel=None):
    """Yield changes per design unit without retaining the complete diff."""
    left = sv_adapter.named_design_units(before, cancel)
    right = sv_adapter.named_design_units(after, cancel)
    if not left and not right:
        raise ValueError("No named design units available for RTL comparison")
    count = 0
    for name in sorted(left.keys() | right.keys()):
        check_cancel(cancel)
        indexes = []
        for source, units in ((before, left), (after, right)):
            ranges = units.get(name)
            if not ranges:
                indexes.append(None)
                continue
            index = sv_adapter.parse_module(source, name, unit_ranges=ranges, cancel=cancel)
            if index.parseLevel != "L1-selective":
                raise ValueError("Complete syntax index required for " + name + ": " +
                                 "; ".join(index.diagnostics or ["partial index"]))
            indexes.append(index)
        for change in compare_nodes(*indexes, cancel=cancel):
            count += 1
            if count > 100_000:
                raise ValueError("RTL diff exceeds 100000 changes")
            yield change


def compare(model, project, artifact, revision, start=0, *, cancel=None):
    if not 0 <= start <= 100_000:
        raise ValueError("Invalid RTL diff page")
    record = model.records.get(artifact, {})
    if record.get("artifactKind") not in {"rtl", "sva", "checker", "test", "uvm"} or artifact not in model.sources:
        raise ValueError("Unknown HDL artifact")
    commit = source_diff.resolve_commit(project, revision)
    key = str(project), record["path"], commit, model.sources[artifact].hash
    def compute():
        # Retain the Git source lease throughout parsing.
        with source_diff.open_old_source(project, commit, record["path"].replace("\\", "/")) as (_, old):
            if max(old.stamp[2], model.sources[artifact].stamp[2]) > sv_adapter.MAX_BYTES:
                # Consume while the Git source lease is open. The temporary index
                # supports bounded page reads without materializing the whole diff.
                return PagedResults(compare_partitioned(old, model.sources[artifact], cancel),
                                    256 * 1024 * 1024, cancel=cancel), "named_design_units"
            before, after = sv_adapter.parse(old, cancel=cancel), sv_adapter.parse(model.sources[artifact], cancel=cancel)
        if before.parseLevel != "L1" or after.parseLevel != "L1":
            raise ValueError("Complete syntax indexes are required: " +
                             "; ".join(before.diagnostics + after.diagnostics or ["partial index"]))
        return compare_nodes(before, after, cancel), "file"
    changes, scope = _cache.get_paged(key, compute, with_scope=True, cancel=cancel)
    return dict(commit=commit, artifactId=artifact, contentHash=model.sources[artifact].hash,
                total=len(changes), start=start, next=start + 100 if start + 100 < len(changes) else None,
                changes=changes[start:start + 100], scope=scope, analysis="syntax candidates; no elaboration")
