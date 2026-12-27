"""Read-only checks of EXT-91 v0.32 vectors using the existing Python engines."""
from sael.combination import integer_partitions
from . import high_order_exploration, exploration_plan

_OPS = {"lt": "<", "le": "<=", "gt": ">", "ge": ">=", "eq": "==", "ne": "!="}


def check_vectors(vectors):
    """Return mismatches by vector ID. Never modifies the fixture."""
    mismatches = []
    for case in vectors["partitions"]:
        comparisons = [dict(operator=_OPS[op], constant=c) for op, c in case["comparisons"]]
        result = integer_partitions.propose(axis="x", lower=case["l"], upper=case["u"],
            comparisons=comparisons, boundaries=case["boundaries"], context={})
        # Endpoint perspectives may split otherwise equivalent reference intervals.
        # Compare the exact union and boundaries required by each reference interval.
        actual = [(int(p["lower"]), int(p["upper"])) for p in result["partitions"]]
        expected = [(int(a), int(b)) for a, b in case["expected"]]
        if (not actual or actual[0][0] != expected[0][0] or actual[-1][1] != expected[-1][1]
                or any(a[1] + 1 != b[0] for a, b in zip(actual, actual[1:]))
                or any(not any(a == lo for a, _ in actual) for lo, _ in expected)):
            mismatches.append(case["id"])
    for case in vectors["counts"]:
        n, k = case["n"], case["k"]
        if k in (2, 3):
            same = exploration_plan.skeleton_count("simultaneous_pair" if k == 2 else "simultaneous_triple", n)
            ordered = (exploration_plan.skeleton_count("ordered_pair", n) if k == 2 else
                       high_order_exploration.skeleton_count("ordered_k", n, k, k))
        else:
            same = high_order_exploration.skeleton_count("simultaneous_k", n, k, k)
            ordered = high_order_exploration.skeleton_count("ordered_k", n, k, k)
        if str(same) != case["same"] or str(ordered) != case["ordered"]:
            mismatches.append(case.get("id", f"count-{n}-{k}"))
    transaction = vectors["transaction"]
    if high_order_exploration.transaction_identities(transaction["k"]) != transaction["expected"]:
        mismatches.append("transaction")
    return mismatches
