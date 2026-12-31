"""Small, deterministic semiconductor-domain type checker for Component extensions.

This evaluates only the documented width-expression subset. It never executes
Python expressions or SystemVerilog, and leaves other extension namespaces alone.
"""
import ast
from fractions import Fraction
import json
import re

from sael.project.resources import RESOURCE_ROOT


INTEGER_TEXT = re.compile(r"[+-]?(?:0|[1-9][0-9]*)\Z")
SIMPLE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
FREQUENCY_SCALE = {"Hz": 1, "kHz": 1_000, "MHz": 1_000_000, "GHz": 1_000_000_000}


class ExpressionError(ValueError):
    def __init__(self, rule, message):
        super().__init__(message)
        self.rule = rule


def _parameter_value(spec, raw):
    kind = spec["type"]
    if kind in {"UInt", "Int"}:
        if type(raw) is int:
            value = raw
        elif isinstance(raw, str) and INTEGER_TEXT.fullmatch(raw):
            value = int(raw, 10)
        else:
            raise ValueError("expected a decimal integer override")
        if kind == "UInt" and value < 0:
            raise ValueError("UInt cannot be negative")
        if "minimum" in spec and value < spec["minimum"]:
            raise ValueError("value is below minimum")
        if "maximum" in spec and value > spec["maximum"]:
            raise ValueError("value is above maximum")
        return value
    if kind == "Bool":
        if type(raw) is bool:
            return raw
        if raw in ("true", "1"):
            return True
        if raw in ("false", "0"):
            return False
        raise ValueError("expected true, false, 1, or 0")
    if not isinstance(raw, str) or raw not in spec["values"]:
        raise ValueError("value is outside the declared Enum")
    return raw


def evaluate_expression(expression, parameters):
    if type(expression) is int:
        result = expression
    elif not isinstance(expression, str) or len(expression) > 256:
        raise ExpressionError("LNG-008", "width expression must be an integer or at most 256 characters")
    else:
        try:
            root = ast.parse(expression, mode="eval").body
        except (SyntaxError, ValueError, RecursionError) as error:
            raise ExpressionError("LNG-008", "invalid width expression") from error
        visited = 0

        def visit(node, depth=0):
            nonlocal visited
            visited += 1
            if visited > 128 or depth > 24:
                raise ExpressionError("LNG-008", "width expression exceeds the complexity limit")
            if isinstance(node, ast.Constant) and type(node.value) is int:
                return node.value
            if isinstance(node, ast.Name):
                if node.id not in parameters:
                    raise ExpressionError("LNG-004", "unknown parameter: " + node.id)
                value = parameters[node.id]
                if type(value) is not int:
                    raise ExpressionError("LNG-001", "width parameter is not an integer: " + node.id)
                return value
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = visit(node.operand, depth + 1)
                return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.BinOp):
                left, right = visit(node.left, depth + 1), visit(node.right, depth + 1)
                if isinstance(node.op, ast.Add):
                    return left + right
                if isinstance(node.op, ast.Sub):
                    return left - right
                if isinstance(node.op, ast.Mult):
                    return left * right
                if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                    if right == 0:
                        raise ExpressionError("LNG-005", "division by zero")
                    quotient = abs(left) // abs(right)
                    if (left < 0) != (right < 0):
                        quotient = -quotient
                    if isinstance(node.op, ast.Mod):
                        return left - quotient * right
                    return quotient
                raise ExpressionError("LNG-008", "operator is not supported in a width expression")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
                args = [visit(arg, depth + 1) for arg in node.args]
                if node.func.id == "clog2" and len(args) == 1:
                    if args[0] <= 0:
                        raise ExpressionError("LNG-005", "clog2 requires a positive integer")
                    return (args[0] - 1).bit_length()
                if node.func.id == "ceil_div" and len(args) == 2:
                    if args[0] < 0 or args[1] <= 0:
                        raise ExpressionError("LNG-005", "ceil_div requires a nonnegative numerator and positive divisor")
                    return (args[0] + args[1] - 1) // args[1]
                if node.func.id in {"min", "max"} and args:
                    return min(args) if node.func.id == "min" else max(args)
                raise ExpressionError("LNG-008", "function or arity is not supported: " + node.func.id)
            raise ExpressionError("LNG-008", "expression contains an unsupported syntax node")

        try:
            result = visit(root)
        except RecursionError as error:
            raise ExpressionError("LNG-008", "width expression nesting is too deep") from error
    return result


def evaluate_width(expression, parameters):
    result = evaluate_expression(expression, parameters)
    if type(result) is not int or result <= 0:
        raise ExpressionError("LNG-002", "evaluated bit width must be a positive integer")
    return result


def check_component(component, profile):
    """Return (compiled extension, diagnostics); extension shape is schema checked."""
    ext = component.get("extensions", {}).get("semiconductor")
    if ext is None:
        return None, []
    diagnostics = []

    def emit(rule, message, warning=False):
        diagnostics.append((rule, message, warning))

    parameters = {}
    declarations = {}
    for item in ext["parameters"]:
        name = item["id"]
        if name in declarations:
            emit("ID-001", "Duplicate semiconductor parameter: " + name)
            continue
        declarations[name] = item
        kind = item["type"]
        if kind in {"UInt", "Int"}:
            if type(item["default"]) is not int:
                emit("LNG-001", "Integer parameter needs an integer default: " + name)
                continue
            if kind == "UInt" and item["default"] < 0:
                emit("LNG-002", "UInt parameter default is negative: " + name)
                continue
            if "minimum" in item and "maximum" in item and item["minimum"] > item["maximum"]:
                emit("LNG-002", "Parameter minimum exceeds maximum: " + name)
                continue
        elif kind == "Bool":
            if type(item["default"]) is not bool:
                emit("LNG-001", "Bool parameter needs a boolean default: " + name)
                continue
            if "minimum" in item or "maximum" in item:
                emit("LNG-001", "Bool parameter cannot declare numeric bounds: " + name)
                continue
        elif kind == "Enum":
            if (not isinstance(item["default"], str) or item["default"] not in item.get("values", [])
                    or "minimum" in item or "maximum" in item):
                emit("LNG-001", "Enum default or domain is invalid: " + name)
                continue
        try:
            parameters[name] = _parameter_value(item, item["default"])
        except ValueError as error:
            emit("LNG-002", "Invalid parameter default " + name + ": " + str(error))

    overrides = profile.get("parameterOverrides", {})
    for name, raw in overrides.items():
        declaration = declarations.get(name)
        if declaration is None:
            emit("LNG-004", "Profile override is not declared: " + name,
                 warning=not ext["parametersComplete"])
            continue
        try:
            parameters[name] = _parameter_value(declaration, raw)
        except ValueError as error:
            emit("LNG-002", "Invalid profile override " + name + ": " + str(error))

    clocks = {item["id"]: item for item in ext["clockDomains"]}
    resets = {item["id"]: item for item in ext["resetDomains"]}
    ports = {item["id"]: item for item in ext["ports"]}
    for label, items in (("clock domain", ext["clockDomains"]), ("reset domain", ext["resetDomains"]),
                         ("port", ext["ports"])):
        ids = [item["id"] for item in items]
        if len(ids) != len(set(ids)):
            emit("ID-001", "Duplicate semiconductor " + label + " id")
    if set(clocks).intersection(resets):
        emit("ID-001", "Clock and reset domain ids must be distinct")
    for name, clock in clocks.items():
        value = Fraction(str(clock["frequency"]["value"])) * FREQUENCY_SCALE[clock["frequency"]["unit"]]
        if value <= 0:
            emit("LNG-003", "Clock frequency must be positive: " + name)
    for name, reset in resets.items():
        if reset["clockDomainId"] not in clocks:
            emit("LNG-004", "Unknown reset clock domain: " + reset["clockDomainId"])
        signal = ports.get(reset["signalPortId"])
        if signal is None or signal["direction"] not in {"input", "inout"}:
            emit("LNG-004", "Reset signal must refer to an input port: " + reset["signalPortId"])

    widths = {}
    for name, port in ports.items():
        if name != port["id"]:
            continue
        data_type = port["dataType"]
        try:
            widths[name] = evaluate_width(data_type["widthExpr"], parameters)
        except ExpressionError as error:
            emit(error.rule, "Port " + name + ": " + str(error))
        clock_id = port.get("clockDomainId")
        reset_id = port.get("resetDomainId")
        if clock_id and clock_id not in clocks:
            emit("LNG-004", "Unknown port clock domain: " + clock_id)
        if reset_id and reset_id not in resets:
            emit("LNG-004", "Unknown port reset domain: " + reset_id)
        elif reset_id and clock_id and resets[reset_id]["clockDomainId"] != clock_id:
            emit("LNG-006", "Port clock and reset domains do not match: " + name)

    compiled = {"parameters": parameters, "portWidths": widths,
                "clockDomains": {name: {"frequencyHz": str(Fraction(str(value["frequency"]["value"])) *
                    FREQUENCY_SCALE[value["frequency"]["unit"]]), "edge": value["edge"]}
                    for name, value in clocks.items()}}
    return compiled, diagnostics


def compare_rtl_ports(component, compiled, rtl_ports=None, error=None):
    """Compare a declared Component interface with one bounded L1 module index."""
    ext = component.get("extensions", {}).get("semiconductor", {})
    declared = {p["id"]: p for p in ext.get("ports", [])}
    diagnostics = []
    rows = {}
    if error:
        diagnostics.append(("LNG-008", "RTL port comparison unavailable: " + error, False))
        compiled["rtlCheck"] = {"status": "unsupported", "module": ext.get("rtlModule"),
                                "artifactId": ext.get("rtlArtifactId"), "ports": rows}
        return diagnostics

    actual_names = set(rtl_ports)
    declared_names = set(declared)
    for name in sorted(declared_names | actual_names):
        spec, rtl = declared.get(name), rtl_ports.get(name)
        row = {"status": "matched"}
        if spec is None:
            row.update(status="rtl_only", rtlDirection=rtl["direction"], rtlWidth=rtl["width"])
            diagnostics.append(("LNG-004", "RTL port is not declared by Component: " + name, False))
        elif rtl is None:
            row.update(status="component_only", direction=spec["direction"],
                       width=compiled.get("portWidths", {}).get(name))
            diagnostics.append(("LNG-004", "Component port is missing from RTL: " + name, False))
        else:
            expected_width = compiled.get("portWidths", {}).get(name)
            row.update(direction=spec["direction"], rtlDirection=rtl["direction"],
                       width=expected_width, rtlWidth=rtl["width"])
            if spec["direction"] != rtl["direction"]:
                row["status"] = "direction_mismatch"
                diagnostics.append(("LNG-001", "Port direction differs from RTL: " + name, False))
            elif rtl["width"] is None:
                row["status"] = "unsupported_width"
                diagnostics.append(("LNG-005", "RTL port width is not statically resolved: " + name, False))
            elif expected_width is not None and expected_width != rtl["width"]:
                row["status"] = "width_mismatch"
                diagnostics.append(("LNG-002", "Port width differs from RTL: " + name, False))
            elif expected_width is None:
                row["status"] = "component_width_unresolved"
                diagnostics.append(("LNG-005", "Component port width is unresolved: " + name, False))
        rows[name] = row
    compiled["rtlCheck"] = {"status": "matched" if not diagnostics else "mismatch",
                            "module": ext.get("rtlModule"), "artifactId": ext.get("rtlArtifactId"),
                            "ports": rows}
    return diagnostics


def compare_rtl_instance(component, compiled, instance=None, error=None):
    """Attach explicit path binding checks without implying signal-width elaboration."""
    ext = component.get("extensions", {}).get("semiconductor", {})
    diagnostics = []
    if error:
        if any(word in error for word in ("missing:", "ambiguous:", "not declared:", "expected")):
            rule = "LNG-004"
        else:
            rule = "LNG-008"
        diagnostics.append((rule, "RTL instance path unavailable: " + error))
        compiled["instanceCheck"] = {"status": "unsupported", "topModule": ext.get("rtlTopModule"),
                                     "path": ext.get("rtlInstancePath", []), "ports": {}}
        return diagnostics

    compiled["instanceCheck"] = instance
    if instance["parameterMismatch"]:
        diagnostics.append(("LNG-002", "Instance parameter values differ from Component profile values"))
    if instance["status"] == "mismatch":
        if instance["missingPorts"] or instance["extraPorts"]:
            diagnostics.append(("LNG-004", "Instance named port set differs: " +
                                ", ".join(instance["missingPorts"] + instance["extraPorts"])))
        if instance["unconnectedPorts"]:
            diagnostics.append(("LNG-005", "Instance ports are explicitly unconnected: " +
                                ", ".join(instance["unconnectedPorts"])))
    return diagnostics


# --- Register map candidate types (docs/37 §8.1). Candidate contract: not part of schemas/record.schema.json. ---
POLICIES = ("RO", "RW", "WO", "W1C", "W1S", "RC", "unknown")
ENDIANNESS = ("little", "big", "unknown")
_ID = re.compile(r"[A-Z][A-Z0-9_-]*\Z")
_PROFILE = re.compile(r"[A-Za-z0-9_.-]+\Z")
_SCHEMA_DEFS = json.loads((RESOURCE_ROOT / "contracts/schemas/register-map-candidate.schema.json")
                          .read_text(encoding="utf8"))["$defs"]
_DEF_OF_KIND = {"RegisterBlock": "registerBlock", "Register": "register", "Field": "field"}
_KINDS = tuple(_DEF_OF_KIND)


def _uint(value, minimum=0):
    return type(value) is int and value >= minimum


def _refs(value):
    return isinstance(value, list) and all(isinstance(v, str) and _ID.match(v) for v in value)


def validate_register_map(records, snapshot_id, profile_id, anchor_ids=None):
    """Diagnostics (list of dict(code, id, message)) for RegisterBlock/Register/Field records; never repairs or infers."""
    diags = []

    def diag(code, rid, message):
        diags.append(dict(code=code, id=rid, message=message))

    if not isinstance(snapshot_id, str) or not snapshot_id or not isinstance(profile_id, str) or not _PROFILE.match(profile_id):
        diag("BAD_CONTEXT", None, "an explicit snapshotId and valid profileId are required")

    by_id = {}
    instances = {}
    for rec in records:
        rid = rec.get("id") if isinstance(rec, dict) else None
        if not isinstance(rid, str) or not _ID.match(rid):
            diag("BAD_ID", rid, "id must match ^[A-Z][A-Z0-9_-]*$")
            continue
        if rid in by_id:
            diag("DUPLICATE_ID", rid, "id is not unique")
            continue
        if rec.get("kind") not in _KINDS:
            diag("UNKNOWN_KIND", rid, "kind must be RegisterBlock, Register or Field")
            continue
        by_id[rid] = rec
        spec = _SCHEMA_DEFS[_DEF_OF_KIND[rec["kind"]]]
        for key in rec:
            if key not in spec["properties"]:
                diag("UNKNOWN_ATTRIBUTE", rid, f"attribute {key} is not defined for {rec['kind']}")
        for key in spec["required"]:
            if key not in rec:
                diag("ATTRIBUTE_MISSING", rid, f"attribute {key} is required for {rec['kind']}")
        if rec.get("snapshotId") != snapshot_id or rec.get("profileId") != profile_id:
            diag("SNAPSHOT_PROFILE_MISMATCH", rid, "snapshotId/profileId differ from the analysed snapshot/profile")
        elif not isinstance(profile_id, str) or not _PROFILE.match(profile_id):
            diag("BAD_PROFILE", rid, "profileId has an invalid form")
        anchors = rec.get("sourceAnchors")
        instance = rec.get("instancePath")
        if instance is not None and (not isinstance(instance, list) or not instance
                                     or not all(isinstance(s, str) and s for s in instance)):
            diag("BAD_INSTANCE_PATH", rid, "instancePath must contain non-empty path segments")
        elif instance is not None and rec["kind"] == "RegisterBlock":
            if tuple(instance) in instances:
                diag("INSTANCE_DUPLICATE", rid, "instancePath is already used by " + instances[tuple(instance)])
            instances.setdefault(tuple(instance), rid)
        if not _refs(anchors) or not anchors:
            diag("ANCHOR_MISSING", rid, "sourceAnchors must be a non-empty list of anchor IDs")
        else:
            for a in anchors:
                if anchor_ids is None or a not in anchor_ids:
                    diag("ANCHOR_UNRESOLVED", rid, "anchor " + a + " is not resolved")

    def ref_list(rec, key, kind):
        value = rec.get(key)
        if not _refs(value):
            diag("BAD_REFS", rec["id"], key + " must be a list of IDs")
            return []
        for ref in value:
            if ref not in by_id or by_id[ref]["kind"] != kind:
                diag("REF_MISSING", rec["id"], f"{key} {ref} is not a {kind} record")
        return [r for r in value if r in by_id and by_id[r]["kind"] == kind]

    owner = {}
    for rid, rec in by_id.items():
        kind = rec["kind"]
        if kind == "RegisterBlock":
            if not _uint(rec.get("baseBytes")):
                diag("BAD_BASE", rid, "baseBytes must be a non-negative integer")
            if not _uint(rec.get("addressBits"), 1):
                diag("BAD_ADDRESS_BITS", rid, "addressBits must be a positive integer")
            if not _uint(rec.get("busBits"), 8) or rec["busBits"] % 8:
                diag("BAD_BUS_BITS", rid, "busBits must be a positive multiple of 8")
            if rec.get("endianness") not in ENDIANNESS:
                diag("BAD_ENDIANNESS", rid, "endianness must be little, big or unknown")
            if not _uint(rec.get("alignmentBytes"), 1):
                diag("BAD_ALIGNMENT", rid, "alignmentBytes must be a positive integer")
            for ref in ref_list(rec, "registerRefs", "Register"):
                if ref in owner:
                    diag("REGISTER_SHARED", ref, f"register is listed by {owner[ref]} and {rid}")
                owner.setdefault(ref, rid)
        elif kind == "Register":
            width, count, stride = rec.get("widthBits"), rec.get("count"), rec.get("strideBytes")
            if not _uint(rec.get("offsetBytes")):
                diag("BAD_OFFSET", rid, "offsetBytes must be a non-negative integer")
            if not _uint(width, 1):
                diag("BAD_WIDTH", rid, "widthBits must be a positive integer")
            if not _uint(count, 1):
                diag("BAD_COUNT", rid, "count must be a positive integer")
            elif stride is not None and not _uint(stride, 1):
                diag("BAD_STRIDE", rid, "strideBytes must be a positive integer when present")
            elif count > 1 and not (_uint(stride, 1) and (not _uint(width, 1) or stride >= (width + 7) // 8)):
                diag("BAD_STRIDE", rid, "count>1 needs strideBytes >= register byte width")
            alias = rec.get("aliasRef")
            if alias is not None and (not isinstance(alias, str) or alias == rid or alias not in by_id or by_id[alias]["kind"] != "Register"):
                diag("ALIAS_TARGET_MISSING", rid, "aliasRef must name another Register")
            domain = rec.get("resetDomainRef")
            if domain is not None and not (isinstance(domain, str) and _ID.match(domain)):
                diag("BAD_RESET_DOMAIN", rid, "resetDomainRef must be an ID or null (unknown)")
            fields = ref_list(rec, "fieldRefs", "Field")
            for f in fields:
                if f in owner:
                    diag("FIELD_SHARED", f, f"field is listed by {owner[f]} and {rid}")
                owner.setdefault(f, rid)
            if _uint(width, 1):
                spans = []
                for f in fields:
                    fr = by_id[f]
                    if _uint(fr.get("lsb")) and _uint(fr.get("msb")) and fr["lsb"] <= fr["msb"]:
                        if fr["msb"] >= width:
                            diag("OUT_OF_RANGE", f, f"msb {fr['msb']} exceeds widthBits {width}")
                        for other, lo, hi in spans:
                            if fr["lsb"] <= hi and lo <= fr["msb"]:
                                diag("OVERLAP", f, "bit range overlaps " + other)
                        spans.append((f, fr["lsb"], fr["msb"]))
        else:
            lsb, msb = rec.get("lsb"), rec.get("msb")
            ranged = _uint(lsb) and _uint(msb) and lsb <= msb
            if not ranged:
                diag("BAD_RANGE", rid, "need integers 0 <= lsb <= msb")
            for key in ("swReadPolicy", "swWritePolicy"):
                if rec.get(key) not in POLICIES:
                    diag("UNKNOWN_POLICY", rid, key + " must be a known policy or 'unknown'")
            for key in ("hwEffects", "updateRules"):
                if not isinstance(rec.get(key), list):
                    diag("BAD_LIST", rid, key + " must be a list")
            value, mask = rec.get("resetValue"), rec.get("resetKnownMask")
            if mask is None:
                diag("RESET_MASK_MISSING", rid, "resetKnownMask absent: every bit is treated as unknown")
            elif ranged:
                width = msb - lsb + 1
                if not _uint(mask) or mask.bit_length() > width:
                    diag("RESET_MASK_OUT_OF_RANGE", rid, "resetKnownMask must fit the field width")
                elif (value is not None and (not _uint(value) or value.bit_length() > width)) or (mask and value is None):
                    diag("RESET_OUT_OF_RANGE", rid, "resetValue must fit the field width")
    # Check byte-address extents without expanding arrays or allocating 2**addressBits.
    for block_id, block in by_id.items():
        if block["kind"] != "RegisterBlock":
            continue
        base, bits, alignment = block.get("baseBytes"), block.get("addressBits"), block.get("alignmentBytes")
        if not (_uint(base) and _uint(bits, 1)):
            continue
        if base.bit_length() > bits:
            diag("ADDRESS_OUT_OF_RANGE", block_id, "baseBytes exceeds addressBits")
        refs = block.get("registerRefs")
        for rid in refs if isinstance(refs, list) else []:
            if not isinstance(rid, str) or rid not in by_id or by_id[rid]["kind"] != "Register":
                continue
            reg = by_id[rid]
            offset, width, count, stride = (reg.get(k) for k in ("offsetBytes", "widthBits", "count", "strideBytes"))
            if not (_uint(offset) and _uint(width, 1) and _uint(count, 1)):
                continue
            address = base + offset
            if _uint(alignment, 1) and (address % alignment or
                    (count > 1 and _uint(stride, 1) and stride % alignment)):
                diag("ADDRESS_ALIGNMENT", rid, "register elements must satisfy block byte alignment")
            if count > 1 and not _uint(stride, 1):
                continue
            last_byte = address + (count - 1) * (stride if count > 1 else 0) + (width + 7) // 8 - 1
            if last_byte.bit_length() > bits:
                diag("ADDRESS_OUT_OF_RANGE", rid, "register extent exceeds block addressBits")
    # Resolve ownership after visiting every register, regardless of record order.
    for rid, rec in by_id.items():
        if rec["kind"] == "Field" and rid not in owner:
            diag("FIELD_ORPHAN", rid, "field is not referenced by any Register")
    return diags


def reset_bits(field):
    """Per-bit reset (LSB first): 0/1 where resetKnownMask=1, None (unknown) otherwise. Unknown is never 0."""
    width = field["msb"] - field["lsb"] + 1
    mask, value = field.get("resetKnownMask"), field.get("resetValue")
    full = (1 << width) - 1
    if not _uint(mask) or mask > full or not (value is None or (_uint(value) and value <= full)):
        return [None] * width
    return [(value >> i) & 1 if (mask >> i) & 1 and value is not None else None for i in range(width)]


def element_address(block, register, index):
    """base + offset + index*stride in bytes; arbitrary precision. Raises on an index outside count or unknown stride."""
    count = register.get("count")
    if not _uint(count, 1):
        raise ValueError("count is unknown")
    if type(index) is not int or not 0 <= index < count:
        raise ValueError("index outside 0..count-1")
    stride = register.get("strideBytes")
    if count > 1 and not _uint(stride, 1):
        raise ValueError("strideBytes is unknown for an array register")
    return block["baseBytes"] + register["offsetBytes"] + index * (stride if count > 1 else 0)


def check_fsm_records(records):
    """Check candidate Fsm/State/Transition records; return (summaries, diagnostics).

    Diagnostics are (rule, record id, message). Missing evidence yields "unknown",
    never a resolved priority, reset state or encoding.
    """
    diagnostics = []

    def emit(rule, rid, message):
        diagnostics.append((rule, rid, message))

    by_id = {}
    for record in records:
        rid = record["id"]
        if rid in by_id:
            emit("ID-001", rid, "Duplicate record id")
            continue
        by_id[rid] = record
    scopes = {(r["snapshotId"], r["profileId"]) for r in by_id.values()}
    if len(scopes) > 1:
        emit("SNP-001", "", "Records mix snapshot/profile scopes: " + ", ".join(sorted("/".join(s) for s in scopes)))
        return {}, diagnostics

    def ref(owner, rid, kind, label):
        target = by_id.get(rid)
        if target is None:
            emit("FSM-REF", owner["id"], label + " is unresolved: " + rid)
        elif target["kind"] != kind:
            emit("FSM-REF", owner["id"], label + " is not a " + kind + ": " + rid)
        elif target["instancePath"] != owner["instancePath"]:
            emit("FSM-INST", owner["id"], label + " belongs to another instance: " + rid)
        else:
            return target
        return None

    summaries = {}
    owned_states, owned_transitions = {}, {}
    for fsm in (r for r in by_id.values() if r["kind"] == "Fsm"):
        fid = fsm["id"]
        states = []
        for sid in fsm["stateRefs"]:
            state = ref(fsm, sid, "State", "stateRef")
            if state:
                states.append(state)
                if owned_states.setdefault(sid, fid) != fid:
                    emit("FSM-REF", sid, "State is shared by FSMs " + owned_states[sid] + " and " + fid)
        state_ids = set(fsm["stateRefs"])
        seen = {}
        for state in states:
            enc = state["encoding"]
            if enc["status"] != "defined":
                continue
            value, width = int(enc["value"]), enc["width"]
            if value.bit_length() > width:
                emit("FSM-ENC", state["id"], "Encoding does not fit its width")
            if fsm["stateType"] == "onehot" and bin(value).count("1") != 1:
                emit("FSM-ENC", state["id"], "One-hot encoding must have exactly one bit set")
            key = (width, value)
            if key in seen:
                emit("FSM-ENC", state["id"], "Duplicate encoding with " + seen[key])
            seen.setdefault(key, state["id"])
        widths = {s["encoding"]["width"] for s in states if s["encoding"]["status"] == "defined"}
        if len(widths) > 1:
            emit("FSM-ENC", fid, "States declare different encoding widths")

        reset = fsm["resetRule"]
        if reset["status"] == "defined" and reset["stateRef"] not in state_ids:
            emit("FSM-REF", fid, "resetRule state is not one of stateRefs: " + reset["stateRef"])
        policy = fsm["illegalStatePolicy"]
        if policy["status"] == "defined":
            if policy["action"] == "recover_to_state":
                if policy.get("stateRef") not in state_ids:
                    emit("FSM-REF", fid, "illegalStatePolicy recovery state is missing or not in stateRefs")
            elif "stateRef" in policy:
                emit("FSM-REF", fid, "illegalStatePolicy stateRef is only valid for recover_to_state")

        outgoing = {}
        broken = len(states) != len(fsm["stateRefs"])
        for tid in fsm["transitionRefs"]:
            tr = ref(fsm, tid, "Transition", "transitionRef")
            if not tr:
                broken = True
                continue
            if owned_transitions.setdefault(tid, fid) != fid:
                emit("FSM-REF", tid, "Transition is shared by FSMs " + owned_transitions[tid] + " and " + fid)
            for side in ("fromRef", "toRef"):
                if tr[side] not in state_ids:
                    emit("FSM-REF", tid, side + " is not one of the FSM stateRefs: " + tr[side])
                    broken = True
            if tr["priority"]["status"] == "defined" and not tr["priorityAnchors"]:
                emit("FSM-PRI", tid, "Defined priority needs priorityAnchors; priority is not inferred")
            if tr["priority"]["status"] == "unknown" and tr["priorityAnchors"]:
                emit("FSM-PRI", tid, "priorityAnchors given while priority is unknown")
            if isinstance(tr["guardRef"], str):
                ref(tr, tr["guardRef"], "Guard", "guardRef")
            for action in tr["actions"]:
                ref(tr, action, "Action", "actionRef")
            outgoing.setdefault(tr["fromRef"], []).append(tr)

        resolved_state_ids = {state["id"] for state in states}
        initial_state = (reset.get("stateRef") if reset["status"] == "defined"
                         and reset.get("stateRef") in resolved_state_ids else None)
        recovery_state = (policy.get("stateRef") if policy["status"] == "defined"
                          and policy.get("action") == "recover_to_state"
                          and policy.get("stateRef") in resolved_state_ids else None)
        if initial_state is not None and not broken:
            reached, todo = {reset["stateRef"]}, [reset["stateRef"]]
            while todo:
                for tr in outgoing.get(todo.pop(), []):
                    if tr["toRef"] not in reached:
                        reached.add(tr["toRef"])
                        todo.append(tr["toRef"])
            for sid in fsm["stateRefs"]:
                if sid not in reached:
                    emit("FSM-REACH", sid, "No transition path from the reset state; guards are not judged")

        priority = {}
        for sid in fsm["stateRefs"]:
            trs = outgoing.get(sid, [])
            if len(trs) < 2:
                priority[sid] = "not_needed"
                continue
            # A priority without its source anchor is not evidence of order.
            values = [t["priority"]["value"] for t in trs
                      if t["priority"]["status"] == "defined" and t["priorityAnchors"]]
            if len(values) != len(trs):
                priority[sid] = "unknown"
            elif len(set(values)) != len(values):
                priority[sid] = "conflict"
                emit("FSM-PRI", sid, "Outgoing transitions share a priority value")
            else:
                priority[sid] = "defined"
        summaries[fid] = {
            "resetRule": reset["status"],
            "illegalStatePolicy": policy["status"],
            "initialState": initial_state,
            "recoveryState": recovery_state,
            # Numeric priorities alone do not specify which direction wins.
            "priorityOrder": "unknown",
            "outgoingPriority": priority,
        }

    for record in by_id.values():
        if record["kind"] == "State" and record["id"] not in owned_states:
            emit("FSM-REF", record["id"], "State is not referenced by any Fsm")
        if record["kind"] == "Transition" and record["id"] not in owned_transitions:
            emit("FSM-REF", record["id"], "Transition is not referenced by any Fsm")
    return summaries, diagnostics
