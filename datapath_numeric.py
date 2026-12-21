"""Core judgments for datapath numeric contract (docs/38 §8.2, §8.4).

Provisional, non-schema structures. Insufficient evidence yields status
"unknown" and never a confirmed value.
"""

UNKNOWN = "unknown"


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def signed_range(width, signed=True):
    if not _int(width) or width < 1:
        raise ValueError("width must be a positive integer")
    return (-(1 << (width - 1)), (1 << (width - 1)) - 1) if signed else (0, (1 << width) - 1)


def required_width(low, high):
    """Smallest two's-complement width holding [low, high]."""
    if low > high:
        raise ValueError("empty range")
    width = 1
    while not (signed_range(width)[0] <= low and high <= signed_range(width)[1]):
        width += 1
    return width


def sum_of_products_width(operand_width, terms, signed=True):
    if not _int(terms) or terms < 1:
        raise ValueError("terms must be a positive integer")
    lo, hi = signed_range(operand_width, signed)
    products = [lo * lo, lo * hi, hi * hi]
    return required_width(min(products) * terms, max(products) * terms)


def round_shift_nearest_even(value, shift):
    if not _int(value) or not _int(shift) or shift < 1:
        raise ValueError("shift must be a positive integer")
    sign = -1 if value < 0 else 1
    divisor = 1 << shift
    q, r = divmod(abs(value), divisor)
    twice = 2 * r
    if twice > divisor or (twice == divisor and q % 2 == 1):
        q += 1
    return sign * q


def saturate(value, width, signed=True):
    lo, hi = signed_range(width, signed)
    return max(lo, min(hi, value))


def wrap(value, width, signed=True):
    m = 1 << width
    value %= m
    if signed and value >= m >> 1:
        value -= m
    return value


def check_sum_of_products(operand_width, terms, accumulator_width, values):
    """Compare an accumulator width and mathematical sum for a vector."""
    needed = sum_of_products_width(operand_width, terms)
    total = sum(a * b for a, b in values)
    lo, hi = signed_range(accumulator_width)
    return {"status": "pass" if lo <= total <= hi and accumulator_width >= needed else "fail",
            "requiredWidth": needed, "mathValue": total, "accumulatorWidth": accumulator_width,
            "overflow": not lo <= total <= hi}


def float_condition(fmt):
    """Float formats need explicit NaN/rounding rules; absent ones are unknown."""
    missing = [k for k in ("nan", "rounding") if not (fmt or {}).get(k)]
    return {"status": UNKNOWN if missing else "defined", "missing": missing}


def stage_table(stages, formats):
    """Stage rows with operand widths; unresolved format refs are unknown, not guessed."""
    rows = []
    for s in stages:
        refs = list(s.get("inputRefs", [])) + list(s.get("outputRefs", []))
        widths = {r: (formats[r]["width"] if r in formats and _int(formats[r].get("width")) else UNKNOWN)
                  for r in refs}
        rows.append({"id": s.get("id"), "operation": s.get("operation"), "widths": widths,
                     "status": UNKNOWN if UNKNOWN in widths.values() else "resolved"})
    return rows
