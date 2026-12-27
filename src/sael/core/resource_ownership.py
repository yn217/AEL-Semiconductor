"""Resource ownership evaluation (docs/resource-ownership-contract.md, EXT-115 candidate). Library only: no
schema/OpenAPI type. Covers synthetic exclusive single-edge evaluation and same/different-resource classification.
ResourceLedger adds shared/counted, reserve/commit/cancel, transfer, generation and reset (docs sec.3-5). Missing evidence yields "hold"/"unknown", never a guess.
"""

POLICIES = ("pre_free_only", "release_then_acquire", "explicit_other", "unspecified")
BASIS_KINDS = ("reset_prefix", "checkpoint")


def exclusive_edge(pre, release, acquire, policy):
    """One edge on an exclusive resource. Returns dict(status, owner, reason); status in ok/violation/unknown.
    Release needs a matching holder; acquire needs pre-free, or same-edge release only under release_then_acquire."""
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}")
    if release is not None and release != pre:
        return dict(status="violation", owner=pre, reason="release by non-holder" if pre is not None else "release of free resource")
    if acquire is None:
        return dict(status="ok", owner=None if release is not None else pre, reason="")
    if pre is None:
        return dict(status="ok", owner=acquire, reason="")
    if release is None:
        return dict(status="violation", owner=pre, reason="acquire while held")
    if policy == "release_then_acquire":
        return dict(status="ok", owner=acquire, reason="")
    if policy == "pre_free_only":
        return dict(status="violation", owner=pre, reason="same-edge reuse not allowed")
    return dict(status="unknown", owner=None, reason=f"policy {policy} gives no same-edge rule")


def classify_pair(a, b):
    """Classify two events {resourceKey, ownerKey, time, evidenceRef}: collision / parallel / hold / same_owner.
    Any verdict needs resourceKey, ownerKey, time and evidenceRef on both events; otherwise hold."""
    for event in (a, b):
        missing = [k for k in ("resourceKey", "ownerKey", "time", "evidenceRef") if event.get(k) in (None, "")]
        if missing:
            return dict(status="hold", reason="missing " + ",".join(missing))
        key = event["resourceKey"]
        if (not isinstance(key, (list, tuple)) or len(key) != 3
                or not all(isinstance(part, str) and part for part in key[:2])
                or not isinstance(key[2], (list, tuple))):
            return dict(status="hold", reason="invalid resourceKey")
    if a["time"] != b["time"]:
        return dict(status="parallel", reason="different time")
    if (tuple(a["resourceKey"][:2]), tuple(a["resourceKey"][2])) != (tuple(b["resourceKey"][:2]), tuple(b["resourceKey"][2])):
        return dict(status="parallel", reason="different resource")
    if a["ownerKey"] == b["ownerKey"]:
        return dict(status="same_owner", reason="same resource, same owner")
    return dict(status="collision", reason="same resource, same time, different owners")


MODES = ("exclusive", "shared", "counted")


def _pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _res(status, reason="", **extra):
    return dict(status=status, reason=reason, **extra)


class ResourceLedger:
    """Ledger for one resourceKey (docs sec.3). Every operation is atomic: a non-ok result leaves state unchanged.
    exclusive: capacity 1. shared: max_holders (+ optional allowed_owners). counted: capacity units.
    reservation_consumes must be set explicitly (True/False) before reserve is used; None gives status unknown.
    transfer is rejected unless transfer_allowed is True. reset starts a new epoch with a free ledger."""

    def __init__(self, resource_key, mode, capacity=None, max_holders=None, allowed_owners=None,
                 reservation_consumes=None, transfer_allowed=False, unit="unit", initial_basis=None):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        if mode == "exclusive":
            capacity = 1 if capacity is None else capacity
            if capacity != 1:
                raise ValueError("exclusive capacity must be 1")
        elif mode == "counted":
            if not _pos_int(capacity):
                raise ValueError("counted needs positive integer capacity")
        else:
            if not _pos_int(max_holders):
                raise ValueError("shared needs positive integer max_holders")
            capacity = max_holders if capacity is None else capacity
        if not _pos_int(capacity):
            raise ValueError("capacity must be a positive integer")
        self.resource_key = list(resource_key)
        self.mode = mode
        self.capacity = capacity
        self.max_holders = max_holders
        self.allowed_owners = None if allowed_owners is None else set(allowed_owners)
        self.reservation_consumes = reservation_consumes
        self.transfer_allowed = transfer_allowed
        self.unit = unit
        self.epoch = 0
        self.generation = 0
        self.holders = {}
        self.reservations = {}
        self.quality = "unknown"
        self.initial_basis = None
        if initial_basis is not None:
            res = self.initialize(initial_basis)
            if res["status"] != "ok":
                raise ValueError(res["reason"])

    @property
    def used_units(self):
        return sum(h["units"] for h in self.holders.values())

    @property
    def reserved_units(self):
        return sum(r["units"] for r in self.reservations.values())

    @property
    def allocation_key(self):
        return [list(self.resource_key), self.epoch, self.generation]

    def snapshot(self):
        return dict(resourceKey=list(self.resource_key), allocationKey=self.allocation_key,
                    holders={k: dict(v) for k, v in self.holders.items()}, usedUnits=self.used_units,
                    pendingReservationRefs=sorted(self.reservations), quality=self.quality,
                    initialBasis=None if self.initial_basis is None else dict(self.initial_basis))

    def _admit(self, owner, units, extra_units=0):
        if not _pos_int(units):
            return "units must be a positive integer"
        if owner in self.holders:
            return "duplicate holder"
        if self.allowed_owners is not None and owner not in self.allowed_owners:
            return "owner not permitted"
        if self.mode == "shared" and len(self.holders) + 1 > self.max_holders:
            return "max holders exceeded"
        if self.used_units + extra_units + units > self.capacity:
            return "capacity exceeded"
        return None

    def _reserved_for_capacity(self):
        return self.reserved_units if self.reservation_consumes else 0

    def _add_holder(self, owner, units, event_ref):
        if not self.holders:
            self.generation += 1
        self.holders[owner] = dict(ownerKey=owner, units=units, acquireEventRef=event_ref)

    def acquire(self, owner, units=1, event_ref=None):
        if owner in (None, ""):
            return _res("unknown", "missing owner")
        err = self._admit(owner, units, self._reserved_for_capacity())
        if err:
            return _res("violation", err)
        self._add_holder(owner, units, event_ref)
        return _res("ok", allocationKey=self.allocation_key)

    def acquire_batch(self, requests):
        """Same-edge acquires judged on total capacity, independent of list order. requests: [(owner, units, event_ref)]."""
        owners = [r[0] for r in requests]
        if len(set(owners)) != len(owners):
            return _res("violation", "duplicate holder")
        if any(not _pos_int(r[1]) for r in requests):
            return _res("violation", "units must be a positive integer")
        for owner, units, _ in requests:
            err = self._admit(owner, units)
            if err:
                return _res("violation", err)
        if self.mode == "shared" and len(self.holders) + len(requests) > self.max_holders:
            return _res("violation", "max holders exceeded")
        total = sum(r[1] for r in requests)
        if self.used_units + self._reserved_for_capacity() + total > self.capacity:
            return _res("violation", "capacity exceeded")
        for owner, units, ref in requests:
            self._add_holder(owner, units, ref)
        return _res("ok", allocationKey=self.allocation_key)

    def reserve(self, reservation_ref, owner, units=1):
        if self.reservation_consumes is None:
            return _res("unknown", "spec does not say whether reservation consumes capacity")
        if reservation_ref in self.reservations:
            return _res("violation", "duplicate reservation")
        if owner in (None, ""):
            return _res("unknown", "missing owner")
        err = self._admit(owner, units, self._reserved_for_capacity())
        if err:
            return _res("violation", err)
        self.reservations[reservation_ref] = dict(ownerKey=owner, units=units)
        return _res("ok")

    def commit(self, reservation_ref, event_ref=None):
        r = self.reservations.get(reservation_ref)
        if r is None:
            return _res("violation", "unknown reservation")
        extra = self._reserved_for_capacity() - (r["units"] if self.reservation_consumes else 0)
        err = self._admit(r["ownerKey"], r["units"], extra)
        if err:
            return _res("violation", err)
        del self.reservations[reservation_ref]
        self._add_holder(r["ownerKey"], r["units"], event_ref)
        return _res("ok", allocationKey=self.allocation_key)

    def cancel(self, reservation_ref):
        if reservation_ref not in self.reservations:
            return _res("violation", "unknown reservation")
        del self.reservations[reservation_ref]
        return _res("ok")

    def release(self, owner, units, allocation_key):
        if list(allocation_key) != self.allocation_key:
            return _res("violation", "stale or mismatched allocationKey")
        h = self.holders.get(owner)
        if h is None:
            return _res("violation", "release by non-holder")
        if not _pos_int(units) or units > h["units"]:
            return _res("violation", "release units exceed held units")
        if units == h["units"]:
            del self.holders[owner]
        else:
            h["units"] -= units
        return _res("ok", holderReleased=owner not in self.holders, resourceFreed=not self.holders)

    def transfer(self, old_owner, new_owner, allocation_key, event_ref=None):
        if not self.transfer_allowed:
            return _res("violation", "transfer not permitted by contract")
        if list(allocation_key) != self.allocation_key:
            return _res("violation", "stale or mismatched allocationKey")
        h = self.holders.get(old_owner)
        if h is None:
            return _res("violation", "transfer from non-holder")
        if new_owner in (None, ""):
            return _res("unknown", "missing owner")
        if new_owner in self.holders:
            return _res("violation", "duplicate holder")
        if self.allowed_owners is not None and new_owner not in self.allowed_owners:
            return _res("violation", "owner not permitted")
        del self.holders[old_owner]
        self.holders[new_owner] = dict(ownerKey=new_owner, units=h["units"], acquireEventRef=event_ref)
        return _res("ok", allocationKey=self.allocation_key)

    def initialize(self, basis):
        """Establish the initial state from a reset prefix or an approved checkpoint (docs sec.3)."""
        if self.holders or self.reservations:
            return _res("violation", "initialize on non-empty ledger")
        kind = basis.get("kind") if isinstance(basis, dict) else None
        if kind not in BASIS_KINDS or not basis.get("ref"):
            return _res("unknown", "initial state basis missing")
        if kind == "checkpoint" and basis.get("approved") is not True:
            return _res("unknown", "checkpoint not approved")
        self.quality = "initialized"
        self.initial_basis = dict(kind=kind, ref=basis["ref"])
        return _res("ok")

    def reset(self, ref=None):
        self.epoch += 1
        self.generation = 0
        self.holders.clear()
        self.reservations.clear()
        if ref is not None:
            self.quality = "initialized"
            self.initial_basis = dict(kind="reset_prefix", ref=ref)
        return _res("ok", allocationKey=self.allocation_key)

    def _fail(self, reason, op):
        return _res("violation", reason, violationSource=op.get("source", "unknown"))

    def apply_edge(self, ops, reuse_policy, clock_domain=None):
        """Judge all operations of one edge against the pre-edge state, then commit atomically.
        ops: dicts with kind (release/acquire/reset), owner, units, allocationKey, eventRef, source, domain, unit.
        Results are order-independent. A reset shares an edge with nothing else (order not specified)."""
        if reuse_policy not in POLICIES:
            raise ValueError(f"unknown policy {reuse_policy!r}")
        if any(o.get("kind") not in ("release", "acquire", "reset") for o in ops):
            raise ValueError("unknown operation kind")
        if any(o.get("kind") == "reset" for o in ops):
            if len(ops) > 1:
                return _res("unknown", "reset order against other operations on the same edge is not specified")
            return self.reset(ref=ops[0].get("ref"))
        if len({o.get("domain") for o in ops}) > 1:
            return _res("unknown", "cross clock-domain order is not fixed by the contract")
        if self.quality != "initialized":
            return _res("unknown", "initial state not established by reset prefix or approved checkpoint")
        for o in ops:
            if o.get("unit") is not None and o["unit"] != self.unit:
                return self._fail("unit mismatch", o)
        releases = [o for o in ops if o["kind"] == "release"]
        acquires = [o for o in ops if o["kind"] == "acquire"]
        if len({r.get("owner") for r in releases}) != len(releases):
            return self._fail("double release", releases[-1])
        after = {k: dict(v) for k, v in self.holders.items()}
        for r in releases:
            if list(r.get("allocationKey") or []) != self.allocation_key:
                return self._fail("stale or mismatched allocationKey", r)
            held = self.holders.get(r.get("owner"))
            if held is None:
                return self._fail("release by non-holder", r)
            units = r.get("units", 1)
            if not _pos_int(units) or units > held["units"]:
                return self._fail("release units exceed held units", r)
            after[r["owner"]]["units"] -= units
            if after[r["owner"]]["units"] == 0:
                del after[r["owner"]]
        if releases and acquires:
            if reuse_policy == "pre_free_only":
                return self._fail("same-edge reuse not allowed", acquires[0])
            if reuse_policy != "release_then_acquire":
                return _res("unknown", f"policy {reuse_policy} gives no same-edge rule")
        remaining = dict(after)
        for a in acquires:
            owner, units = a.get("owner"), a.get("units", 1)
            if owner in (None, ""):
                return _res("unknown", "missing owner")
            if not _pos_int(units):
                return self._fail("units must be a positive integer", a)
            if owner in after:
                return self._fail("duplicate holder", a)
            if self.allowed_owners is not None and owner not in self.allowed_owners:
                return self._fail("owner not permitted", a)
            after[owner] = dict(ownerKey=owner, units=units, acquireEventRef=a.get("eventRef"))
        if self.mode == "shared" and len(after) > self.max_holders:
            return self._fail("max holders exceeded", acquires[0])
        if sum(v["units"] for v in after.values()) + self._reserved_for_capacity() > self.capacity:
            return self._fail("capacity exceeded", acquires[0])
        if acquires and not remaining:
            self.generation += 1
        self.holders = after
        return _res("ok", allocationKey=self.allocation_key,
                    released=[r["owner"] for r in releases], acquired=[a["owner"] for a in acquires])


    def check_invariants(self):
        bad = []
        if self.mode == "exclusive" and len(self.holders) > 1:
            bad.append("exclusive holder count")
        if self.mode == "shared" and len(self.holders) > self.max_holders:
            bad.append("shared max holders")
        if not 0 <= self.used_units <= self.capacity:
            bad.append("capacity range")
        if self.reservation_consumes and self.used_units + self.reserved_units > self.capacity:
            bad.append("reservation double count")
        if any(not _pos_int(h["units"]) for h in self.holders.values()):
            bad.append("units")
        return bad


CONTRACT_FIELDS = ("id", "revision", "profileId", "resourceRef", "coordinateAxes", "capacity", "mode",
                   "acquireRule", "releaseRule", "reusePolicy", "resetPolicy", "sourceAnchorRefs")
FINDING_STATUS = ("violation", "unknown", "pending", "stale", "pass_limited")


def validate_contract(c):
    """Return a list of problems in an OwnershipContract dict; empty means well-formed."""
    problems = [f"missing {f}" for f in CONTRACT_FIELDS if c.get(f) in (None, "", [])]
    if problems:
        return problems
    if c["mode"] not in MODES:
        problems.append("unknown mode")
    if c["reusePolicy"] not in POLICIES:
        problems.append("unknown reusePolicy")
    axes = c["coordinateAxes"]
    if not isinstance(axes, list) or len(set(axes)) != len(axes):
        problems.append("coordinateAxes must be unique")
    if not _pos_int(c["capacity"]):
        problems.append("capacity must be a positive integer")
    return problems


def resource_key(contract, instance_ref, coordinates):
    """resourceKey=[instanceRef, resourceRef, canonicalCoordinates]. None (correlation unknown) when the
    instance or any declared coordinate axis is not observed."""
    problems = validate_contract(contract)
    if problems:
        raise ValueError("; ".join(problems))
    if instance_ref in (None, ""):
        return None
    axes = contract["coordinateAxes"]
    if not isinstance(coordinates, dict) or set(coordinates) != set(axes):
        return None
    values = [coordinates[a] for a in axes]
    if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
        return None
    return [instance_ref, contract["resourceRef"], values]


def make_finding(contract_ref, scope_digest, resource_key_, allocation_key, event_refs, obligation_ref,
                 status, reason, expected, observed, source_refs, violation_source=None):
    if status not in FINDING_STATUS:
        raise ValueError(f"unknown finding status {status!r}")
    return dict(contractRef=contract_ref, scopeDigest=scope_digest, resourceKey=resource_key_,
                allocationKey=allocation_key, eventRefs=list(event_refs), obligationRef=obligation_ref,
                status=status, reason=reason, expected=expected, observed=observed,
                sourceRefs=list(source_refs), violationSource=violation_source)


def ownership_history(contract, instance, coordinates, basis, edges):
    """Evaluate a bounded, explicitly ordered single-resource trace for the workbench."""
    problems = validate_contract(contract)
    if problems:
        raise ValueError("; ".join(problems))
    key = resource_key(contract, instance, coordinates)
    if key is None:
        return dict(resourceKey=None, rows=[], status="unknown", reason="resource identity incomplete")
    if not isinstance(edges, list) or len(edges) > 500:
        raise ValueError("expected up to 500 edges")
    mode = contract["mode"]
    ledger = ResourceLedger(key, mode, capacity=contract["capacity"],
                            max_holders=contract["capacity"] if mode == "shared" else None,
                            initial_basis=basis)
    rows = []
    previous = None
    for edge in edges:
        if not isinstance(edge, dict) or type(edge.get("time")) is not int or not edge.get("domain"):
            raise ValueError("edge needs an integer time and domain")
        time, domain = edge["time"], edge["domain"]
        if previous and (domain != previous[0] or time <= previous[1]):
            rows.append(dict(time=time, status="unknown", reason="edge ordering or domain unresolved",
                             ledger=ledger.snapshot()))
            break
        previous = domain, time
        ops = edge.get("operations")
        if not isinstance(ops, list) or len(ops) > 100 or any(not isinstance(o, dict) for o in ops):
            raise ValueError("invalid edge operations")
        if any(not o.get("eventRef") or not o.get("evidenceRef") for o in ops):
            result = _res("unknown", "event evidence missing")
        else:
            normalized = [dict(o, domain=domain, ref=o.get("eventRef")) for o in ops]
            result = ledger.apply_edge(normalized, contract["reusePolicy"], domain)
        rows.append(dict(time=time, domain=domain, operations=ops, **result, ledger=ledger.snapshot()))
        # An unknown edge cannot establish the next pre-state.
        if result["status"] == "unknown":
            break
    status = ("violation" if any(r["status"] == "violation" for r in rows) else
              "unknown" if not rows or any(r["status"] == "unknown" for r in rows) else "pass_limited")
    return dict(resourceKey=key, rows=rows, status=status, contractRef=f'{contract["id"]}@{contract["revision"]}')
