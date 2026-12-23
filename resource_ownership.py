"""Resource ownership evaluation (docs/resource-ownership-contract.md, EXT-115 candidate). Library only: no
schema/OpenAPI type. Covers synthetic exclusive single-edge evaluation and same/different-resource classification.
ResourceLedger adds shared/counted, reserve/commit/cancel, transfer, generation and reset (docs sec.3-5). Missing evidence yields "hold"/"unknown", never a guess.
"""

POLICIES = ("pre_free_only", "release_then_acquire", "explicit_other", "unspecified")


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
    if a["time"] != b["time"]:
        return dict(status="parallel", reason="different time")
    if list(a["resourceKey"]) != list(b["resourceKey"]):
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
                 reservation_consumes=None, transfer_allowed=False):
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
        self.epoch = 0
        self.generation = 0
        self.holders = {}
        self.reservations = {}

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
                    pendingReservationRefs=sorted(self.reservations))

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

    def reset(self):
        self.epoch += 1
        self.generation = 0
        self.holders.clear()
        self.reservations.clear()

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
