"""Read-only EXT-148 ordinal boundary probe for finite rectangular spaces.

Checks supplied pages against independent mixed-radix arithmetic. No case
enumeration, constraint evaluation, or coverage approval is performed.
"""
from math import prod
import re

_DECIMAL = re.compile(r"0|[1-9][0-9]*")


def ordinal(value):
    if not isinstance(value, str) or len(value) > 128 or not _DECIMAL.fullmatch(value):
        raise ValueError("Expected canonical decimal ordinal string (max 128 digits)")
    return int(value)


class OrdinalBoundaryProbe:
    def __init__(self, axes):
        self.axes = tuple((key, tuple(values)) for key, values in axes)
        if not self.axes or len({key for key, _ in self.axes}) != len(self.axes):
            raise ValueError("Explicit unique axes required")
        if any(not values or len(set(values)) != len(values) for _, values in self.axes):
            raise ValueError("Nonempty unique axis values required")
        self.total = prod(len(values) for _, values in self.axes)
        if self.total >= 10 ** 128:
            raise ValueError("Ordinal exceeds supported contract")

    def selection(self, position):
        if not 0 <= position < self.total:
            raise ValueError("Position outside space")
        result = {}
        for key, values in reversed(self.axes):
            position, digit = divmod(position, len(values))
            result[key] = values[digit]
        return result

    def position(self, selection):
        """Invert mixed-radix selection without enumerating the space."""
        if not isinstance(selection, dict) or set(selection) != {key for key, _ in self.axes}:
            raise ValueError("Invalid row selection")
        position = 0
        for key, values in self.axes:
            try:
                digit = values.index(selection[key])
            except ValueError:
                raise ValueError("Invalid row selection") from None
            position = position * len(values) + digit
        return position

    def inspect(self, page, requested_start, size, filtered=False):
        start = ordinal(requested_start)
        if type(size) is not int or not 1 <= size <= 100 or start > self.total:
            raise ValueError("Invalid page request")
        if ordinal(page["total"]) != self.total or ordinal(page["start"]) != start:
            raise ValueError("Page scope mismatch")
        if page.get("constraintsEvaluated") is not False:
            raise ValueError("Constraint evaluation must remain explicit")
        rows = page["rows"]
        if len(rows) > size:
            raise ValueError("Page exceeds size")
        if filtered:
            scanned = page.get("scanned")
            if type(scanned) is not int or not 0 <= scanned <= min(1000, self.total-start):
                raise ValueError("Invalid scanned count")
            end = start + scanned
            if len(rows) > scanned:
                raise ValueError("More results than scanned")
            previous = start - 1
            for row in rows:
                position = self.position(row.get("selections"))
                if not start <= position < end or position <= previous:
                    raise ValueError("Filtered row outside scan or out of order")
                previous = position
        else:
            end = min(self.total, start + size)
            if len(rows) != end-start:
                raise ValueError("Incomplete unfiltered page")
            for index, row in enumerate(rows, start):
                if row["selections"] != self.selection(index):
                    raise ValueError("Ordinal selection mismatch")
        following = page.get("next")
        if (following is None and end != self.total or
            following is not None and (ordinal(following) != end or end <= start or end >= self.total)):
            raise ValueError("Invalid continuation")
        return dict(total=str(self.total), next=following, remaining=str(self.total-end),
                    constraintsEvaluated=False)
