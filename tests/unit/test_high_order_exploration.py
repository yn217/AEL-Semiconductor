import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import high_order_exploration as h


def raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


# counts match the contract vectors (n=10)
assert h.skeleton_count("simultaneous_k", 10, 4, 6) == 715
assert h.skeleton_count("ordered_k", 10, 4, 6) == 10000
assert h.skeleton_count("simultaneous_k", 0, 4, 6) == 0
assert h.skeleton_count("ordered_k", 1, 5, 6) == 1

# M2 arity and over-limit arity are rejected
assert raises(h.skeleton_count, "simultaneous_k", 5, 3, 6)
assert raises(h.skeleton_count, "ordered_k", 5, 7, 6)
assert raises(h.skeleton_count, "bogus", 5, 4, 6)

# unranking is a bijection onto the expected sets
ops = ["a", "b", "c"]
sim = [h.skeleton_at("simultaneous_k", ops, 4, i, 6) for i in range(15)]
assert len(set(sim)) == 15 and all(list(t) == sorted(t) for t in sim)
assert sim[0] == ("a",) * 4 and sim[-1] == ("c",) * 4
ordered = [h.skeleton_at("ordered_k", ops, 4, i, 6) for i in range(81)]
assert len(set(ordered)) == 81 and ordered[0] == ("a",) * 4 and ordered[1] == ("a", "a", "a", "b")
assert raises(h.skeleton_at, "ordered_k", ops, 4, 81, 6)

# ordered triples are M3 (not M2): n^3 distinct sequences, simultaneous triples stay M2
assert h.skeleton_count("ordered_k", 3, 3, 6) == 27
ordered3 = [h.skeleton_at("ordered_k", ops, 3, i, 6) for i in range(27)]
assert len(set(ordered3)) == 27 and ordered3[1] == ("a", "a", "b") and ordered3[-1] == ("c", "c", "c")
assert raises(h.skeleton_at, "ordered_k", ops, 3, 27, 6)
assert raises(h.skeleton_count, "simultaneous_k", 3, 3, 6)

# huge counts stay exact
assert h.skeleton_count("ordered_k", 1000, 6, 6) == 10 ** 18

# transaction identities (restricted growth strings)
assert h.transaction_identities(3) == ["000", "001", "010", "011", "012"]
assert h.transaction_identity_count(4) == 15 == len(h.transaction_identities(4))
assert h.transaction_identities(4, 13, 10) == ["0122", "0123"]
assert raises(h.transaction_identity_count, 0)

# resources
r = h.resource_assignments({"o2": ["x", "y"], "o1": [0, 1, 2]})
assert r["total"] == 6 and r["at"](0) == {"o1": 0, "o2": "x"} and r["at"](5) == {"o1": 2, "o2": "y"}
assert raises(h.resource_assignments, {"o1": []})
assert raises(h.resource_assignments, {"o1": [1, 1]})

# clock domains: cross-domain is unknown without an approved schedule
assert h.classify_time(["clk"])["status"] == "expandable"
assert h.classify_time(["wclk", "rclk"])["status"] == "unknown"
assert h.classify_time(["wclk", "rclk"], True)["status"] == "unknown"
schedule = dict(state="approved", reviewRef="REV-1", tickByDomain={"wclk": {"0": 0, "1": 4},
                                                                   "rclk": {"0": 2, "1": 4}})
assert h.classify_time(["wclk", "rclk"], schedule)["scope"] == "listed_edges_only"
assert h.classify_time(["wclk", "rclk"], dict(schedule, reviewRef=""))["status"] == "unknown"
assert h.classify_time(["wclk", "missing"], schedule)["status"] == "unknown"
assert h.classify_time(["wclk", "rclk"], dict(schedule, tickByDomain={
    "wclk": {"0": 4, "1": 2}, "rclk": {"0": 2}}))["status"] == "unknown"
assert h.temporal_relation(dict(domain='wclk', edge=1), dict(domain='rclk', edge=1), schedule)['relation'] == 'same_tick'
assert h.temporal_relation(dict(domain='wclk', edge=0), dict(domain='rclk', edge=1), schedule)['relation'] == 'before'
assert h.temporal_relation(dict(domain='wclk', edge=2), dict(domain='rclk', edge=1), schedule)['status'] == 'unknown'
assert h.temporal_relation(dict(domain='wclk', edge=0), dict(domain='rclk', edge=0))['status'] == 'unknown'

# record
rec = h.build_record("snap", ["b", "a", "c"], "simultaneous_k", 4, 6, {"o1": [0, 1]}, ["wclk", "rclk"])
assert rec["skeletonTotal"] == "15" and rec["transactionIdentities"] == "15" and rec["resourceAssignments"] == "2"
assert rec["time"]["status"] == "unknown" and rec["evaluated"] is False and rec["approved"] is False
assert rec["separateFromM2"] and rec["outOfScope"][0]["count"] is None
assert rec["inputDigest"] == h.build_record("snap", ["a", "c", "b"], "simultaneous_k", 4, 6, {"o1": [0, 1]},
                                            ["wclk", "rclk"])["inputDigest"]
assert raises(h.build_record, "s", ["a", "a"], "ordered_k", 4, 6)

# maxEdges / maxInFlight outside is explicit with unknown (null) count and absent when not given
limited = h.build_record("snap", ["a", "b"], "ordered_k", 3, 6, max_edges=2, max_in_flight=1)
assert [x["count"] for x in limited["outOfScope"]] == [None, None, None]
assert limited["inputs"]["maxEdges"] == 2 and limited["inputs"]["maxInFlight"] == 1
assert len(rec["outOfScope"]) == 1
assert raises(lambda: h.build_record("s", ["a"], "ordered_k", 3, 6, max_edges=-1))
assert raises(lambda: h.build_record("s", ["a"], "ordered_k", 3, 6, max_in_flight="2"))
print("high-order exploration tests passed")
