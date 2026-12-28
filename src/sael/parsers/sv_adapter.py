"""Candidate-only SystemVerilog L1 index. No preprocessing/elaboration."""
from bisect import bisect_left, bisect_right
from collections import defaultdict, OrderedDict
from hashlib import sha256
from array import array
from functools import lru_cache
from concurrent.futures import Future
from threading import Lock
import re
from source_index import Changed, IndexCancelled
from analysis_budget import SV_PARSE_BUDGET


def _type_text(data_type):
    return " ".join(str(data_type).split()) if data_type is not None else None

MAX_BYTES = 8 * 1024**2
SELECTIVE_INDEX_BYTES = 1024**2
MAX_SELECTED_UNIT_BYTES = 32 * 1024**2
MAX_LINE_BYTES = 8 * 1024**2
MODULE_CACHE_MIN_BYTES = 512 * 1024
MAX_NODES = 100_000
MAX_DIAGNOSTICS = 128


class BoundedDiagnostics(list):
    """Retain representative errors and the exact count of omitted messages."""
    def __init__(self):
        super().__init__()
        self.omitted = 0

    def append(self, message):
        message = str(message)[:512]
        if len(self) < MAX_DIAGNOSTICS:
            super().append(message)
        else:
            self.omitted += 1
            summary = f"Additional SV diagnostics omitted: {self.omitted}"
            if len(self) == MAX_DIAGNOSTICS:
                super().append(summary)
            else:
                self[-1] = summary

    def extend(self, messages):
        for message in messages:
            self.append(message)
_SAFE_DIRECTIVE = re.compile(
    rb"[ \t]*`(?:timescale[ \t]+(?:1|10|100)[ \t]*(?:s|ms|us|ns|ps|fs)"
    rb"[ \t]*/[ \t]*(?:1|10|100)[ \t]*(?:s|ms|us|ns|ps|fs)"
    rb"|default_nettype[ \t]+(?:wire|none)|resetall|celldefine|endcelldefine)"
    rb"[ \t]*(?://[^\r\n]*)?(?:\r?\n)?"
)


_PREPROCESS_TOKENS = re.compile(rb'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|'
                                rb'"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|\\[^\s]+|`')


def _prepare_syntax(raw):
    """Preserve offsets, ignoring backticks in comments, strings and escaped names.

    Return None for actual preprocessing, which can access files or expand
    tokens outside the original source coordinates.
    """
    if b"\0" in raw:
        return None
    if b"`" not in raw:
        return raw
    result = None
    for token in _PREPROCESS_TOKENS.finditer(raw):
        if token.group() != b'`':
            continue
        start = raw.rfind(b'\n', 0, token.start()) + 1
        newline = raw.find(b'\n', token.end())
        end = len(raw) if newline < 0 else newline + 1
        line = raw[start:end]
        if not _SAFE_DIRECTIVE.fullmatch(line):
            return None
        if result is None:
            result = bytearray(raw)
        result[start:end] = re.sub(rb"[^\r\n]", b" ", line)
    return bytes(result) if result is not None else raw


class NodeBudgetExceeded(ValueError):
    """The AST index reached its global node limit."""

KINDS = frozenset("""
ModuleDeclaration ImplicitAnsiPort ExplicitAnsiPort ParameterDeclaration
DataDeclaration NetDeclaration ContinuousAssign AlwaysBlock AlwaysFFBlock
AlwaysCombBlock AlwaysLatchBlock ConditionalStatement CaseStatement
ReturnStatement ExpressionStatement HierarchicalInstance PropertyDeclaration
AssertPropertyStatement AssumePropertyStatement CoverPropertyStatement
ConditionalPredicate AssignmentExpression NonblockingAssignmentExpression
""".split())


def _name(node, kind=None):
    kind = kind or node.kind.name
    if kind == "Declarator":
        return node.name.valueText
    if kind == "ModuleDeclaration":
        return node.header.name.valueText
    if kind == "ImplicitAnsiPort":
        return node.declarator.name.valueText
    if kind in ("ParameterDeclaration", "NetDeclaration", "DataDeclaration"):
        return node.declarators[0].name.valueText
    if kind == "ContinuousAssign":
        return node.assignments[0].left.getFirstToken().valueText
    if kind == "HierarchicalInstance" and node.decl:
        return node.decl.name.valueText
    if kind == "ExpressionStatement":
        return node.expr.getFirstToken().valueText
    if kind in ("AssignmentExpression", "NonblockingAssignmentExpression"):
        return node.left.getFirstToken().valueText
    if getattr(node, "label", None):
        return node.label.name.valueText
    if kind == "PropertyDeclaration":
        return node.name.valueText
    return kind


def _symbol(node, kind=None, kind_cache=None, scope_cache=None):
    node_kind = kind or node.kind.name
    context = ()
    chain = []
    parent = node.parent
    while parent is not None:
        cached = scope_cache.get(parent) if scope_cache is not None else None
        if cached is not None:
            context = cached
            break
        if kind_cache is not None:
            parent_kind = kind_cache.get(parent)
            if parent_kind is None:
                parent_kind = parent.kind.name
                kind_cache[parent] = parent_kind
        else:
            parent_kind = parent.kind.name
        scope = None
        if parent_kind == "ModuleDeclaration":
            scope = parent.header.name.valueText
        elif parent_kind == "SequentialBlockStatement" and parent.blockName:
            scope = parent.blockName.name.valueText
        elif parent_kind == "GenerateBlock" and parent.beginName:
            scope = parent.beginName.name.valueText
        elif parent_kind == "FunctionDeclaration":
            scope = parent.prototype.name.getFirstToken().valueText
        chain.append((parent, scope))
        parent = parent.parent
    for ancestor, scope in reversed(chain):
        if scope:
            context += (scope,)
        if scope_cache is not None:
            scope_cache[ancestor] = context
    return ".".join((*context, _name(node, node_kind)))


class Index:
    def __init__(self, source):
        self.source = source
        self.hash = source.hash
        self.parseLevel = "L0"
        self.version = None
        self.diagnostics = BoundedDiagnostics()
        self.nodes = []
        self._symbols = defaultdict(list)
        self._exact = defaultdict(list)
        self._starts = array("Q")
        self.modules = defaultdict(list)
        self.module_spans = []
        self._module_span_lookup = None
        self._parameter_defaults = defaultdict(dict)
        self._parameter_types = defaultdict(dict)
        self.module_signal_widths = {}
        self.instances = defaultdict(list)
        self.assignment_reads = []
        self.assignment_controls = []
        self.dependency_hints_truncated = False

    def _build(self, tree, syntax, raw, base_offset=0, base_line=1, base_column=1, cancel=None):
        self._module_span_lookup = None
        pending = []
        kind_cache = {}
        scope_cache = {}
        control_cache = {}
        def enclosing_controls(node):
            chain = []
            parent = node.parent
            inherited = ()
            for _ in range(64):
                if parent is None or parent.kind.name == "ModuleDeclaration":
                    break
                if parent in control_cache:
                    inherited = control_cache[parent]
                    break
                chain.append(parent)
                parent = parent.parent
            else:
                # Do not cache a truncated ancestor chain as complete.
                self.dependency_hints_truncated = True
                return ()
            for ancestor in reversed(chain):
                kind = ancestor.kind.name
                names = set(inherited)
                if kind in ("ConditionalStatement", "CaseStatement", "StandardCaseItem"):
                    expression = (ancestor.predicate if kind == "ConditionalStatement" else
                                  ancestor.expr if kind == "CaseStatement" else ancestor.expressions)
                    def collect_control(token):
                        if (len(names) < 33 and hasattr(token, "rawText")
                                and token.kind.name == "Identifier"):
                            names.add(token.valueText)
                    if hasattr(expression, "visit"):
                        expression.visit(collect_control)
                    else:
                        for part in expression:
                            if hasattr(part, "visit"):
                                part.visit(collect_control)
                if len(names) > 32:
                    self.dependency_hints_truncated = True
                inherited = tuple(sorted(names)[:32])
                if len(control_cache) < MAX_NODES:
                    control_cache[ancestor] = inherited
            return inherited
        # Dense source-token maps must not use Python integer objects: a
        # million tokens would otherwise need tens of MiB just for offsets.
        offsets, starts = array("Q"), array("Q")
        tokens = bytearray()

        visited = 0
        def check_cancel():
            if cancel is not None and cancel.is_set():
                raise IndexCancelled('SV analysis canceled')

        def collect(node):
            nonlocal visited
            visited += 1
            if visited % 1024 == 0:
                check_cancel()
            if isinstance(node, syntax.SyntaxNode):
                kind = node.kind.name
                # Keep the declaration anchor for compatibility. For a list,
                # expose every individual name at its own source range too.
                list_declarator = (kind == "Declarator" and node.parent is not None
                    and node.parent.kind.name in ("DataDeclaration", "NetDeclaration", "ParameterDeclaration")
                    and len(node.parent.declarators) > 1)
                if kind in KINDS or list_declarator:
                    kind_cache[node] = kind
                    if len(self.nodes) + len(pending) >= MAX_NODES:
                        raise NodeBudgetExceeded("Syntax node budget exceeded")
                    region = node.sourceRange
                    pending.append((region.start.offset, region.end.offset, node, kind))
            elif node.rawText:
                raw_token = node.rawText.encode("utf8")
                offsets.append(node.location.offset)
                starts.append(len(tokens))
                tokens.extend(len(raw_token).to_bytes(4, "big"))
                tokens.extend(raw_token)

        check_cancel()
        tree.root.visit(collect)
        check_cancel()
        starts.append(len(tokens))
        encoded = memoryview(tokens)
        points = {}
        cursor = 0
        line, column = base_line, base_column
        for number, position in enumerate(sorted({edge for left, right, _, _ in pending for edge in (left, right)})):
            if number % 1024 == 0:
                check_cancel()
            segment = raw[cursor:position]
            newlines = segment.count(b"\n")
            if newlines:
                line += newlines
                column = len(segment[segment.rfind(b"\n") + 1:].decode("utf8")) + 1
            else:
                column += len(segment.decode("utf8"))
            points[position] = (line, column)
            cursor = position
        for number, (left, right, node, kind) in enumerate(sorted(pending, key=lambda p: (p[0], -p[1]))):
            if number % 256 == 0:
                check_cancel()
            first, a = points[left]
            last, b = points[right]
            lo, hi = (starts[bisect_left(offsets, x)] for x in (left, right))
            digest = sha256(b"sv-token-v1\0")
            digest.update(encoded[lo:hi])
            fp = digest.hexdigest()
            key = (_symbol(node, kind, kind_cache, scope_cache), kind)
            locator = dict(type="sv_ast", symbol=key[0], nodeKind=key[1], normalizedFingerprint=fp)
            span = dict(startLine=first, startColumn=a, endLine=last, endColumn=b)
            item = dict(locator=locator, span=span,
                        startByte=base_offset + left, endByte=base_offset + right)
            self.nodes.append(item)
            self._starts.append((first << 32) | a)
            self._symbols[key].append(item)
            self._exact[key + (fp,)].append(item)
            if kind in ("AssignmentExpression", "NonblockingAssignmentExpression"):
                # Syntax-level read names are search hints only. They do not
                # establish elaborated connectivity or prove a trace.
                names = set()
                def collect_reads(token):
                    if hasattr(token, "rawText") and token.kind.name == "Identifier":
                        if len(names) < 33:
                            names.add(token.valueText)
                node.right.visit(collect_reads)
                if len(names) > 32:
                    self.dependency_hints_truncated = True
                for name in sorted(names)[:32]:
                    if len(self.assignment_reads) < MAX_NODES:
                        self.assignment_reads.append((name, base_offset + left, base_offset + right))
                    else:
                        self.dependency_hints_truncated = True
                for name in enclosing_controls(node):
                    if len(self.assignment_controls) < MAX_NODES:
                        self.assignment_controls.append((name, base_offset + left, base_offset + right))
                    else:
                        self.dependency_hints_truncated = True
            if kind == "ModuleDeclaration":
                self.module_spans.append(((first, a), (last, b)))
                self.modules[_name(node, kind)].append(node)
                self._index_module_declarations(node)
        if self.dependency_hints_truncated:
            message = "Dependency hints exceeded syntax index budget"
            if message not in self.diagnostics:
                self.diagnostics.append(message)
            self.parseLevel = "L1-partial"
        else:
            self.parseLevel = "L1"

    @staticmethod
    def _const_integer(expr, parameters=None):
        """Read the deliberately small constant subset needed for port ranges."""
        import ast
        import operator
        text = str(expr).strip().replace("$clog2", "clog2")
        if len(text) > 256:
            return None
        text = re.sub(r"\b(\d+)'[sS]?[dD](\d+)\b", r"\2", text)
        try:
            tree = ast.parse(text, mode="eval")
        except (SyntaxError, ValueError):
            return None
        nodes = list(ast.walk(tree))
        if len(nodes) > 128:
            return None
        def depth(n):
            children = list(ast.iter_child_nodes(n))
            return 1 + max((depth(child) for child in children), default=0)
        try:
            if depth(tree) > 24:
                return None
        except RecursionError:
            return None
        ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
               ast.FloorDiv: operator.floordiv, ast.Div: operator.floordiv,
               ast.Mod: operator.mod}
        parameters = parameters or {}
        def visit(n):
            if isinstance(n, ast.Expression): return visit(n.body)
            if isinstance(n, ast.Constant) and type(n.value) is int: return n.value
            if isinstance(n, ast.Name): return parameters.get(n.id)
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
                value = visit(n.operand)
                return value if isinstance(n.op, ast.UAdd) else -value
            if isinstance(n, ast.BinOp) and type(n.op) in ops:
                left, right = visit(n.left), visit(n.right)
                if isinstance(n.op, (ast.Div, ast.FloorDiv)) and right == 0: return None
                result = ops[type(n.op)](left, right)
                return result if abs(result).bit_length() <= 4096 else None
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and len(n.args) == 1:
                value = visit(n.args[0])
                if value is None:
                    return None
                if n.func.id == "clog2" and value > 0:
                    return (value - 1).bit_length()
            return None
        try:
            return visit(tree)
        except (ArithmeticError, TypeError, ValueError):
            return None

    def _index_module_declarations(self, module):
        module_name = _name(module, "ModuleDeclaration")
        params = self._parameter_defaults[module_name]
        parameters = getattr(module.header, "parameters", None)
        if parameters is not None:
            for declaration in parameters.declarations:
                if not hasattr(declaration, "kind") or declaration.kind.name != "ParameterDeclaration":
                    continue
                keyword = getattr(declaration, "keyword", None)
                if not keyword or keyword.kind.name != "ParameterKeyword":
                    continue
                for declarator in declaration.declarators:
                    init = getattr(declarator, "initializer", None)
                    expr = getattr(init, "expr", None) if init else None
                    value = self._const_integer(expr, params) if expr is not None else None
                    self._parameter_types[module_name][declarator.name.valueText] = _type_text(
                        getattr(declaration, "type", None))
                    if value is not None:
                        params[declarator.name.valueText] = value

        ports = {}
        port_list = getattr(module.header, "ports", None)
        if port_list is None:
            self.modules[module_name][-1] = None
            return
        supported = True
        previous_type_dims, previous_direction, previous_scalar, previous_type = [], "", True, None
        for node in port_list.ports:
            if getattr(getattr(node, "kind", None), "name", None) == "Comma":
                continue
            if not hasattr(node, "kind") or node.kind.name != "ImplicitAnsiPort":
                # Non-ANSI and interface/modport ports need a different
                # elaboration-aware resolver.
                supported = False
                continue
            header = node.header
            direction = getattr(getattr(header, "direction", None), "valueText", "")
            declarator = node.declarator
            name = declarator.name.valueText
            if direction or str(header.dataType).strip():
                type_dims = list(getattr(header.dataType, "dimensions", []))
                scalar_element = header.dataType.kind.name in {"ImplicitType", "LogicType", "BitType", "RegType"}
                type_text = _type_text(header.dataType)
            else:
                # ANSI comma continuations inherit the preceding port type.
                type_dims = previous_type_dims
                direction = previous_direction
                scalar_element = previous_scalar
                type_text = previous_type
            previous_type_dims, previous_direction, previous_scalar, previous_type = (
                type_dims, direction, scalar_element, type_text)
            dims = list(type_dims)
            dims.extend(getattr(declarator, "dimensions", []))
            width = 1
            width_range = None
            if dims:
                if len(dims) != 1:
                    width = None
                else:
                    spec = getattr(dims[0], "specifier", None)
                    selector = getattr(spec, "selector", None)
                    if not selector or selector.kind.name != "SimpleRangeSelect":
                        width = None
                    else:
                        width_range = (str(selector.left), str(selector.right))
                        left = self._const_integer(selector.left, params)
                        right = self._const_integer(selector.right, params)
                        width = abs(left-right)+1 if left is not None and right is not None else None
            ports[name] = {"direction": direction, "width": width, "widthRange": width_range, "type": type_text}
            if not scalar_element or list(getattr(declarator, "dimensions", [])):
                ports[name]["scalarCheckUnsupported"] = True
        if not supported or len(ports) != len([p for p in port_list.ports
                                                if getattr(getattr(p, "kind", None), "name", None) == "ImplicitAnsiPort"]):
            self.modules[module_name][-1] = None
            return
        self.modules[module_name][-1] = {"ports": ports}

        # Only direct module declarations are visible in this map. Nested
        # scopes and parameter-dependent widths need elaboration.
        widths, direct_declarations = {}, set()
        for member in module.members:
            if getattr(getattr(member, "kind", None), "name", None) not in {"DataDeclaration", "NetDeclaration"}:
                continue
            direct_declarations.add(member)
            data_type = member.type
            dimensions = list(getattr(data_type, "dimensions", []))
            width = 1 if data_type.kind.name in {"ImplicitType", "LogicType", "BitType", "RegType"} else None
            if dimensions and width is not None:
                selector = getattr(getattr(dimensions[0], "specifier", None), "selector", None)
                bounds = (str(selector.left).strip(), str(selector.right).strip()) if (
                    len(dimensions) == 1 and selector and selector.kind.name == "SimpleRangeSelect") else ()
                width = (abs(int(bounds[0])-int(bounds[1]))+1 if bounds and all(
                    re.fullmatch(r"[+-]?\d{1,12}", part) for part in bounds) else None)
            for declarator in member.declarators:
                if not hasattr(declarator, "name"):
                    continue
                name = declarator.name.valueText
                if len(widths) >= MAX_NODES:
                    widths = None
                    break
                widths[name] = None if name in widths or list(declarator.dimensions) else width
            if widths is None:
                break
        self.module_signal_widths[module_name] = widths

        def collect_instances(node):
            if (self.module_signal_widths.get(module_name) is not None and hasattr(node, "kind")
                    and node.kind.name in {"DataDeclaration", "NetDeclaration"}
                    and node not in direct_declarations):
                # Even unnamed generate scopes can shadow module signals.
                for declarator in node.declarators:
                    if hasattr(declarator, "name"):
                        name = declarator.name.valueText
                        if len(widths) >= MAX_NODES and name not in widths:
                            self.module_signal_widths[module_name] = None
                            break
                        widths[name] = None
            if not hasattr(node, "kind") or node.kind.name != "HierarchyInstantiation":
                return
            overrides = getattr(node, "parameters", None)
            override_rows = []
            parameter_mode = "none"
            if overrides is not None:
                parameter_mode = "named"
                for item in overrides.parameters:
                    if not hasattr(item, "kind") or item.kind.name == "Comma":
                        continue
                    if item.kind.name != "NamedParamAssignment":
                        parameter_mode = "unsupported"
                        override_rows = []
                        break
                    override_rows.append({"name": item.name.valueText, "expression": str(item.expr).strip()})
            for instance in node.instances:
                connection_rows = []
                connection_mode = "named"
                for item in instance.connections:
                    if not hasattr(item, "kind") or item.kind.name == "Comma":
                        continue
                    if item.kind.name != "NamedPortConnection":
                        connection_mode = "unsupported"
                        connection_rows = []
                        break
                    connection_rows.append({
                        "name": item.name.valueText,
                        # .name is an implicit named connection; .name() is open.
                        "expression": (str(item.expr).strip() if item.expr is not None else
                                       item.name.valueText if not str(item.openParen).strip() else None),
                    })
                self.instances[module_name].append({
                    "module": node.type.valueText,
                    "instance": instance.decl.name.valueText,
                    "parameterMode": parameter_mode,
                    "parameterOverrides": list(override_rows),
                    "connectionMode": connection_mode,
                    "connections": connection_rows,
                })

        for member in module.members:
            if hasattr(member, "visit"):
                member.visit(collect_instances)

    def module_ports(self, name, parameters=None):
        """Return one unambiguous module port map using this cached parse index."""
        if self.parseLevel not in {"L1", "L1-selective"}:
            return None, "complete L1 parse required"
        modules = self.modules.get(name, [])
        if len(modules) != 1 or not isinstance(modules[0], dict):
            return None, "module missing, ambiguous, or unsupported"
        defaults = self._parameter_defaults.get(name, {})
        if parameters is None:
            parameters = defaults
        if set(parameters) != set(defaults) or any(type(v) is not int for v in parameters.values()):
            return None, "Component and RTL parameter declarations differ"
        ports = {}
        for name, port in modules[0]["ports"].items():
            row = dict(port)
            if port["widthRange"] is not None:
                left = self._const_integer(port["widthRange"][0], parameters)
                right = self._const_integer(port["widthRange"][1], parameters)
                row["width"] = abs(left-right)+1 if left is not None and right is not None else None
            ports[name] = row
        return ports, None

    def module_parameters(self, name):
        if self.parseLevel not in {"L1", "L1-selective"}:
            return None, "complete L1 parse required"
        if len(self.modules.get(name, [])) != 1:
            return None, "module missing or ambiguous"
        return dict(self._parameter_defaults.get(name, {})), None

    def module_parameter_types(self, name):
        if self.parseLevel not in {"L1", "L1-selective"}:
            return None, "complete L1 parse required"
        if len(self.modules.get(name, [])) != 1:
            return None, "module missing or ambiguous"
        return dict(self._parameter_types.get(name, {})), None

    def bind(self, anchors):
        """Bind original verified ranges to syntax nodes beginning within them."""
        if self.parseLevel not in {"L1", "L1-selective"}:
            return {}
        from source_index import ValidationReader
        # A batch shares one version-checked file handle and decoded line
        # blocks, including when many anchors cover the same source lines.
        with ValidationReader(self.source) as reader:
            return self._bind_ranges(anchors, reader)

    def _contains_module_range(self, begin, end):
        # Prefix maxima also handle nested modules. The nearest start alone
        # would reject ranges spanning a nested module and its parent.
        if self._module_span_lookup is None:
            starts, ends = [], []
            for left, right in sorted(self.module_spans):
                starts.append(left)
                ends.append(max(right, ends[-1]) if ends else right)
            self._module_span_lookup = starts, ends
        starts, ends = self._module_span_lookup
        i = bisect_right(starts, begin) - 1
        return begin < end and i >= 0 and end <= ends[i]

    def _bind_ranges(self, anchors, reader):
        result = {}
        digests = OrderedDict()
        for anchor in anchors:
            snap = anchor["snapshot"]
            if (snap["contentHash"] != self.hash or anchor["locator"]["type"] != "range"
                    or not self.parseLevel.startswith("L1")):
                continue
            span = snap["span"]
            if self.parseLevel == "L1-selective":
                begin = (span["startLine"], span["startColumn"])
                end = (span["endLine"], span["endColumn"])
                if not self._contains_module_range(begin, end):
                    continue
            count = span["endLine"] - span["startLine"] + 1
            if count < 1 or count > 192:
                continue
            key = tuple(span[k] for k in ("startLine", "startColumn", "endLine", "endColumn"))
            digest = digests.get(key)
            if digest is None:
                try:
                    text = reader.range_text(*key, max_bytes=1024**2)
                except (OSError, UnicodeError, ValueError):
                    continue
                digest = sha256(text.encode("utf8")).hexdigest()
                digests[key] = digest
                if len(digests) > 4096:
                    digests.popitem(last=False)
            else:
                digests.move_to_end(key)
            if digest != anchor["locator"]["textHash"]:
                continue
            lo = (span["startLine"] << 32) | span["startColumn"]
            hi = (span["endLine"] << 32) | span["endColumn"]
            first = bisect_left(self._starts, lo)
            if first >= len(self.nodes) or self._starts[first] >= hi:
                continue
            last = bisect_right(self._starts, self._starts[first])
            choices = self.nodes[first:last]
            distance = min(abs(((n["span"]["endLine"] << 32) | n["span"]["endColumn"])-hi)
                           for n in choices)
            best = [n for n in choices
                    if abs(((n["span"]["endLine"] << 32) | n["span"]["endColumn"])-hi) == distance]
            if len(best) == 1:
                result[anchor["id"]] = best[0]["locator"].copy()
        return result

    def resolve(self, anchors, baseline=None):
        """Group lookup with explicit ambiguity. Spans refer to complete AST nodes."""
        anchors = list(anchors)
        if baseline is None:
            baseline = self.bind(anchors)
        results = {}
        for a in anchors:
            aid = a["id"]
            loc = baseline.get(aid, a["locator"])
            status, nodes = "unsupported", []
            if self.parseLevel.startswith("L1") and loc["type"] == "sv_ast":
                key = (loc["symbol"], loc["nodeKind"])
                nodes = self._exact.get(key + (loc["normalizedFingerprint"],), [])
                if nodes:
                    status = "resolved" if len(nodes) == 1 else "ambiguous"
                else:
                    nodes = self._symbols.get(key, [])
                    status = "changed" if nodes else "missing"
            results[aid] = dict(status=status, candidateOnly=True, count=len(nodes),
                                span=nodes[0]["span"] if status == "resolved" else None,
                                candidates=[x["span"] for x in nodes[:16]])
        return results


_UNITS = {"module": "endmodule", "macromodule": "endmodule", "interface": "endinterface",
          "program": "endprogram", "package": "endpackage", "checker": "endchecker",
          "primitive": "endprimitive", "config": "endconfig"}


@lru_cache(maxsize=len(_UNITS))
def _unit_bulk_markers(end_keyword):
    return (b'"', b'\\', b'`', b'/*', b'(*', end_keyword.encode('ascii'))


def _skip_unit_lines(stream, end_keyword):
    peek = getattr(stream, "peek", None)
    if peek is None:
        return b""
    data = peek(65536)[:65536]
    # Whole lines before the first possible lexical transition are safe,
    # including ordinary // comments and division. bytes.find runs in C.
    boundary = len(data)
    for marker in _unit_bulk_markers(end_keyword):
        at = data.find(marker, 0, boundary)
        if at >= 0:
            boundary = at
    end = data.rfind(b'\n', 0, boundary) + 1
    if end:
        return stream.read(end)
    # Generated RTL often contains quoted comments on every line. Inspect only
    # code before //, avoiding a regex search for each comment token. A quote
    # or escape before // still delegates the line to the full lexer.
    end = 0
    keyword = end_keyword.encode('ascii')
    previous = None
    for line in data.split(b'\n')[:-1]:
        # Generated buses frequently repeat the same line within a buffer.
        if line == previous:
            end += len(line) + 1
            continue
        code = line.partition(b'//')[0]
        if (b'"' in code or b'\\' in code or b'`' in code or b'/*' in code
                or b'(*' in code or keyword in code):
            break
        previous = line
        end += len(line) + 1
    return stream.read(end) if end else b""


def _large_units(stream, source, cancel_event=None):
    """Find bounded top-level design units without buffering the full file."""
    block = string = escaped = attribute = False
    current = None
    previous = None
    offset = line_no = 0
    source.check(stream)
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("RTL scan canceled")
        if current and not (block or string or attribute or escaped):
            skipped = _skip_unit_lines(stream, current[3])
            if skipped:
                if b"\0" in skipped:
                    raise ValueError("Non-text source is unsupported in large-file AST mode")
                offset += len(skipped)
                line_no += skipped.count(b"\n")
                continue
        raw = stream.readline(MAX_LINE_BYTES + 1)
        if not raw:
            break
        if len(raw) > MAX_LINE_BYTES and not raw.endswith(b"\n"):
            raise ValueError("Physical source line exceeds the 8 MiB lexical scan budget")
        if b"\0" in raw:
            raise ValueError("Non-text source is unsupported in large-file AST mode")
        i = 0
        # Inside a design unit, ordinary code cannot change the unit boundary.
        # Keep the full lexer for lines that can alter its lexical state or
        # contain the closing keyword. This avoids a Python loop per token on
        # the bulk of generated RTL.
        if current and not (block or string or attribute or escaped):
            # A line comment is safe to discard only when its prefix contains
            # no string, escape, attribute, or block-comment opener.
            comment = raw.find(b'//')
            code = raw[:comment] if comment >= 0 else raw
            if (current[3].encode('ascii') not in code and b'/*' not in code
                    and b'(*' not in code and b'"' not in code
                    and b'\\' not in code and b'`' not in code):
                i = len(raw)
        column_cursor_byte = 0
        column_cursor_value = 1
        while i < len(raw):
            if block or attribute:
                marker = b"*/" if block else b"*)"
                end = raw.find(marker, i)
                if end < 0:
                    break
                block = attribute = False
                i = end + 2
                continue
            if string:
                byte = raw[i]
                if escaped:
                    escaped = False
                elif byte == 92:
                    escaped = True
                elif byte == 34:
                    string = False
                i += 1
                continue
            if raw.startswith(b"//", i):
                break
            if raw.startswith(b"/*", i):
                block = True
                i += 2
                continue
            if raw.startswith(b"(*", i):
                prior = i - 1
                while prior >= 0 and raw[prior] in b" \t\r":
                    prior -= 1
                if prior >= 0 and raw[prior] == 64:  # event control @(*)
                    i += 1
                    continue
                attribute = True
                i += 2
                continue
            byte = raw[i]
            if byte == 34:
                string = True
                i += 1
                continue
            if byte == 96:
                if _SAFE_DIRECTIVE.fullmatch(raw):
                    break
                raise ValueError("Preprocessing is unsupported in large-file AST mode")
            if byte == 92:
                i += 1
                while i < len(raw) and raw[i] not in b" \t\r\n":
                    i += 1
                previous = None
                continue
            if (65 <= byte <= 90) or (97 <= byte <= 122) or byte == 95:
                start = i
                i += 1
                while i < len(raw) and ((65 <= raw[i] <= 90) or (97 <= raw[i] <= 122) or
                                        (48 <= raw[i] <= 57) or raw[i] in b"_$"):
                    i += 1
                word = raw[start:i].decode("ascii")
                if current is None and word in _UNITS and not (word == "module" and previous == "extern"):
                    column = column_cursor_value + len(raw[column_cursor_byte:start].decode("utf8"))
                    column_cursor_byte, column_cursor_value = start, column
                    current = (offset + start, line_no + 1, column, _UNITS[word])
                elif current and word == current[3]:
                    yield current[0], offset + i, current[1], current[2]
                    current = None
                previous = word
                continue
            if byte == 59:
                previous = None
            elif byte not in b" \t\r\n":
                previous = None
            i += 1
        if string and not escaped:
            string = False
        elif escaped:
            escaped = False
        offset += len(raw)
        line_no += raw.count(b"\n")
    source.check(stream)
    if current:
        raise ValueError(f"Unterminated design unit at line {current[1]}: expected {current[3]}")


def _unit_module_name(stream, start, end, *, all_kinds=False):
    # Headers may span lines and contain comments. Read only enough to identify
    # the declaration, with a bounded budget for pathological headers.
    position = stream.tell()
    try:
        stream.seek(start)
        remaining = min(end - start, 64 * 1024)
        prefix = b""
        kinds = set(_UNITS) if all_kinds else {"module", "macromodule"}
        token = re.compile(rb"[A-Za-z_][A-Za-z0-9_$]*")
        def unresolved():
            if words and words[0] in kinds:
                raise ValueError("Design unit name unresolved: header exceeds budget or is unsupported")
            return None
        words = []
        while remaining:
            chunk = stream.read(min(256, remaining))
            if not chunk:
                break
            prefix += chunk
            remaining -= len(chunk)
            pos, words = 0, []
            while pos < len(prefix):
                if prefix[pos] in b" \t\r\n\f":
                    pos += 1
                elif prefix.startswith(b"//", pos):
                    newline = prefix.find(b"\n", pos + 2)
                    if newline < 0:
                        break
                    pos = newline + 1
                elif prefix.startswith(b"/*", pos):
                    close = prefix.find(b"*/", pos + 2)
                    if close < 0:
                        break
                    pos = close + 2
                else:
                    match = token.match(prefix, pos)
                    if not match:
                        if pos == len(prefix) - 1 and prefix[pos] == 47 and remaining:
                            break
                        return unresolved()
                    if match.end() == len(prefix) and len(prefix) < end - start:
                        break
                    word = match.group().decode("ascii")
                    words.append(word)
                    pos = match.end()
                    if len(words) == 1 and word not in kinds:
                        return None
                    if len(words) == 2 and word not in ("automatic", "static"):
                        return word
                    if len(words) == 3:
                        return word
        return unresolved()
    finally:
        stream.seek(position)


def module_names(source):
    """Scan unit boundaries and return module names without building ASTs."""
    found = []
    with source.path.open("rb") as stream:
        for start, end, _, _ in _large_units(stream, source):
            name = _unit_module_name(stream, start, end)
            if name is not None:
                found.append(name)
    return found


def module_units(source, cancel_event=None):
    """Index module boundaries for repeated selective parsing of one snapshot."""
    found = defaultdict(list)
    with source.path.open("rb") as stream:
        source.check(stream)
        for start, end, line, column in _large_units(stream, source, cancel_event):
            name = _unit_module_name(stream, start, end)
            if name is not None:
                found[name].append((start, end, line, column))
        source.check(stream)
    return dict(found)


def cached_module_units(project, source, cancel_event=None):
    """Reuse complete lexical module boundaries across server restarts."""
    import json
    import sqlite3
    import time
    from contextlib import closing
    from source_index import cache_dir

    limit, max_units = 16 * 1024 * 1024, 100_000
    def check():
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled('SV unit indexing canceled')
        with source.path.open('rb') as stream:
            source.check(stream)

    check()
    key = 'module-units-v1:' + source.hash
    database = None
    try:
        database = cache_dir(project) / 'sv-module-units-v1.sqlite'
        with closing(sqlite3.connect(database, timeout=2)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS units (key TEXT PRIMARY KEY, data BLOB, digest TEXT, used REAL)')
            row = db.execute('SELECT data,digest FROM units WHERE key=? AND length(data)<=?', (key, limit)).fetchone()
        if row and isinstance(row[0], bytes) and sha256(key.encode() + row[0]).hexdigest() == row[1]:
            entries = json.loads(row[0])
            if not isinstance(entries, list) or len(entries) > max_units:
                raise ValueError('invalid unit cache')
            result, previous = {}, 0
            for i, entry in enumerate(entries):
                if i % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise IndexCancelled('SV unit indexing canceled')
                name, start, end, line, column = entry
                if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*', name)
                        or any(type(v) is not int for v in (start, end, line, column))
                        or not previous <= start < end <= source.stamp[2]
                        or not 1 <= line <= source.lines or not 1 <= column <= 2**31):
                    raise ValueError('invalid unit cache entry')
                result.setdefault(name, []).append((start, end, line, column))
                previous = end
            check()
            return result
    except (OSError, sqlite3.Error, ValueError, TypeError, UnicodeError):
        pass  # Cache failure must never replace the source scan.

    result = module_units(source, cancel_event)
    check()
    if database is not None and sum(map(len, result.values())) <= max_units:
        entries = sorted((start, end, line, column, name) for name, ranges in result.items()
                         for start, end, line, column in ranges)
        data = json.dumps([[name, start, end, line, column] for start, end, line, column, name in entries],
                          separators=(',', ':')).encode()
        if len(data) <= limit:
            try:
                with closing(sqlite3.connect(database, timeout=2)) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS units (key TEXT PRIMARY KEY, data BLOB, digest TEXT, used REAL)')
                    db.execute('INSERT OR REPLACE INTO units VALUES (?,?,?,?)',
                               (key, data, sha256(key.encode() + data).hexdigest(), time.time()))
                    db.execute('DELETE FROM units WHERE key NOT IN (SELECT key FROM units ORDER BY used DESC LIMIT 8)')
            except (OSError, sqlite3.Error):
                pass
    return result


def named_design_units(source, cancel_event=None):
    """Index named design units for selective lookup of non-module anchors."""
    found, count = defaultdict(list), 0
    with source.path.open('rb') as stream:
        source.check(stream)
        for start, end, line, column in _large_units(stream, source, cancel_event):
            name = _unit_module_name(stream, start, end, all_kinds=True)
            if name is None:
                raise ValueError(f'Design unit name unresolved at line {line}')
            count += 1
            if count > MAX_NODES:
                raise ValueError('Design unit index exceeds the unit budget')
            found[name].append((start, end, line, column))
        source.check(stream)
    return dict(found)


def candidate_named_units_batch(source, ordered, symbols, cancel_event=None):
    """Scan the source once for bounded groups of identifiers."""
    symbols = sorted(set(symbols))
    return _candidate_named_units_batch(source, ordered, symbols, cancel_event)


def _candidate_named_units_batch(source, ordered, symbols, cancel_event=None):
    """Collect conservative candidate units in one sequential source pass.

    A missing result means the caller must use the full index. Substring
    matching deliberately includes comments and references.
    """
    from bisect import bisect_right
    names = {s.encode('ascii'): s for s in symbols
             if len(s) <= 256 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*', s)}
    result = {s: [] for s in symbols}
    if not names:
        return {s: None for s in symbols}
    # Keep each regex bounded while sharing the source read and unit index
    # across all groups. A group that exceeds its match budget is declined.
    names_list = list(names)
    groups = []
    for i in range(0, len(names_list), 1024):
        group = {n: names[n] for n in names_list[i:i + 1024]}
        lengths = sorted({len(n) for n in group})
        pattern = re.compile(b'(?=(' + b'|'.join(re.escape(n) for n in sorted(group, key=len, reverse=True)) + b'))')
        groups.append([group, lengths, pattern, 0])
    starts = [u[0] for u in ordered]
    totals = defaultdict(int)
    overlap = max(map(len, names)) - 1
    tail, offset, processed = b'', 0, 0
    with source.path.open('rb') as stream:
        source.check(stream)
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise IndexCancelled('RTL candidate scan canceled')
            chunk = stream.read(256 * 1024)
            data = tail + chunk
            base = offset - len(tail)
            limit = len(data) if not chunk else max(0, len(data) - overlap)
            for group_state in groups:
                group, lengths, pattern, matches = group_state
                if pattern is None:
                    continue
                for match in pattern.finditer(data, max(0, processed - base)):
                    if match.start() >= limit:
                        break
                    matches += 1
                    if matches > 1000000:
                        for name in group.values():
                            result[name] = None
                        group_state[2] = None
                        break
                    pos = base + match.start()
                    unit_index = bisect_right(starts, pos) - 1
                    longest = match.group(1)
                    # Alternatives at one position may be prefixes of one another.
                    for length in lengths:
                        if length > len(longest):
                            break
                        name = group.get(longest[:length])
                        if name is None or result[name] is None:
                            continue
                        if unit_index < 0 or pos + length > ordered[unit_index][1]:
                            result[name] = None
                            continue
                        unit = ordered[unit_index]
                        if not result[name] or result[name][-1] != unit:
                            result[name].append(unit)
                            totals[name] += unit[1] - unit[0]
                            if len(result[name]) > 64 or totals[name] > MAX_SELECTED_UNIT_BYTES:
                                result[name] = None
                group_state[3] = matches
            if all(group_state[2] is None for group_state in groups):
                break
            processed = base + limit
            if not chunk:
                break
            offset += len(chunk)
            tail = data[-overlap:] if overlap else b''
        source.check(stream)
    return {s: units or None for s, units in result.items()}


def candidate_named_units(source, ordered, symbol, cancel_event=None):
    """Find every possible unit for a simple identifier, or decline safely.

    Substring matches deliberately include comments and references. A match
    outside a unit or an excessive candidate budget requires full parsing.
    """
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*', symbol):
        return None
    needle = symbol.encode('ascii')
    selected, total = [], 0
    with source.path.open('rb') as stream:
        source.check(stream)
        def contains(start, end):
            stream.seek(start)
            tail = b''
            while start < end:
                if cancel_event is not None and cancel_event.is_set():
                    raise IndexCancelled('RTL candidate scan canceled')
                chunk = stream.read(min(256 * 1024, end - start))
                if not chunk:
                    raise Changed('source changed during candidate scan')
                data = tail + chunk
                if needle in data:
                    return True
                tail = data[-(len(needle)-1):] if len(needle) > 1 else b''
                start += len(chunk)
            return False
        cursor = 0
        for unit in ordered:
            start, end, _, _ = unit
            if start < cursor or contains(cursor, start):
                source.check(stream)
                return None
            if contains(start, end):
                selected.append(unit)
                total += end - start
                if len(selected) > 64 or total > MAX_SELECTED_UNIT_BYTES:
                    source.check(stream)
                    return None
            cursor = end
        if contains(cursor, source.stamp[2]):
            source.check(stream)
            return None
        source.check(stream)
    return selected or None


@lru_cache(maxsize=8)
def _navigation_units(source):
    units = module_units(source)
    return sorted((start, end) for entries in units.values() for start, end, _, _ in entries)


_navigation_lock = Lock()
_navigation_builds = {}


def _navigation_module(source, start, end):
    key = (source, start, end)
    with _navigation_lock:
        future = _navigation_builds.get(key)
        owner = future is None
        if owner:
            future = _navigation_builds[key] = Future()
    if not owner:
        return future.result()
    try:
        result = _navigation_module_cached(source, start, end)
    except BaseException as error:
        with _navigation_lock:
            _navigation_builds.pop(key, None)
            future.set_exception(error)
        raise
    with _navigation_lock:
        _navigation_builds.pop(key, None)
        future.set_result(result)
    return result


@lru_cache(maxsize=4)
def _navigation_module_cached(source, start, end):
    if not 0 <= end - start <= MAX_SELECTED_UNIT_BYTES:
        return None
    with SV_PARSE_BUDGET.reserve(end - start):
        return _navigation_module_impl(source, start, end)


def _navigation_module_impl(source, start, end):
    """Index simple module-local names. Refuse unsupported or shadowed names."""
    if end - start > MAX_SELECTED_UNIT_BYTES:
        return None
    try:
        from pyslang import syntax
    except ImportError:
        return None
    with source.path.open("rb") as stream:
        source.check(stream)
        stream.seek(start)
        raw = stream.read(end - start)
        source.check(stream)
    raw = _prepare_syntax(raw)
    if raw is None:
        return None
    tree = syntax.SyntaxTree.fromText(raw.decode("utf8"))
    if any(d.isError() for d in tree.diagnostics):
        return None
    modules = []
    tree.root.visit(lambda node: modules.append(node) if
                    getattr(getattr(node, "kind", None), "name", "") == "ModuleDeclaration" else None)
    if len(modules) != 1:
        return None
    module = modules[0]
    declarations = {}

    def declare(node):
        for declarator in getattr(node, "declarators", ()):
            if getattr(getattr(declarator, "kind", None), "name", "") != "Declarator":
                continue
            token = declarator.name
            declarations[token.location.offset] = token.valueText

    parameters = getattr(module.header, "parameters", None)
    if parameters:
        for node in parameters.declarations:
            if getattr(getattr(node, "kind", None), "name", "") == "ParameterDeclaration":
                declare(node)
    ports = getattr(module.header, "ports", None)
    if ports:
        for node in ports.ports:
            if getattr(getattr(node, "kind", None), "name", "") == "ImplicitAnsiPort":
                token = node.declarator.name
                declarations[token.location.offset] = token.valueText
    for node in module.members:
        if getattr(getattr(node, "kind", None), "name", "") in {
                "DataDeclaration", "NetDeclaration", "ParameterDeclaration"}:
            declare(node)

    definitions, blocked = defaultdict(list), set()
    # One bit per source byte bounds the navigation index even for millions
    # of repeated identifiers. Token text is read only for the clicked range.
    reference_starts = bytearray((end - start + 7) // 8)
    module_starts = bytearray((end - start + 7) // 8)
    excluded_ranges = []
    def mark(bits, offset):
        if 0 <= offset < end - start:
            bits[offset >> 3] |= 1 << (offset & 7)
    for offset, name in declarations.items():
        definitions[name].append(offset)

    def visit_instantiation(node):
        token = node.type
        name = token.valueText
        if token.kind.name == "Identifier" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name):
            mark(module_starts, token.location.offset)

    def visit_declarator(node):
        token = node.name
        if token.location.offset not in declarations:
            blocked.add(token.valueText)

    def visit_identifier(node):
        parent = getattr(getattr(node, "parent", None), "kind", None)
        if getattr(parent, "name", "") in {"ScopedName", "MemberAccessExpression"}:
            return
        token = node.getFirstToken()
        mark(reference_starts, token.location.offset)

    def visit_excluded_scope(node):
        span = node.sourceRange
        excluded_ranges.append((span.start.offset, span.end.offset))

    # Filter kinds in slang's native traversal. Calling Python for every
    # expression and statement dominates the cold index time on large RTL.
    module.visit(lookup_table={
        syntax.SyntaxKind.HierarchyInstantiation: visit_instantiation,
        syntax.SyntaxKind.Declarator: visit_declarator,
        syntax.SyntaxKind.IdentifierName: visit_identifier,
        syntax.SyntaxKind.FunctionDeclaration: visit_excluded_scope,
        syntax.SyntaxKind.TaskDeclaration: visit_excluded_scope,
        syntax.SyntaxKind.GenerateBlock: visit_excluded_scope,
        syntax.SyntaxKind.ClassDeclaration: visit_excluded_scope,
    })
    # Clear excluded scopes in bulk after traversal. This avoids walking the
    # Python parent chain for every identifier in a large module.
    for lo, hi in excluded_ranges:
        if not 0 <= lo < hi <= end - start:
            return None
        first, last = lo >> 3, (hi - 1) >> 3
        if first == last:
            reference_starts[first] &= ~(((1 << (hi - lo)) - 1) << (lo & 7))
        else:
            reference_starts[first] &= (1 << (lo & 7)) - 1
            reference_starts[first + 1:last] = bytes(last - first - 1)
            reference_starts[last] &= ~((1 << (((hi - 1) & 7) + 1)) - 1)
    return definitions, blocked, reference_starts, module_starts


def _navigation_name(source, start, end, offset, starts):
    """Read a bounded ASCII identifier and require an AST-marked token start."""
    if not start <= offset < end:
        return None
    first, last = max(start, offset - 256), min(end, offset + 257)
    with source.path.open("rb") as stream:
        source.check(stream)
        stream.seek(first)
        raw = stream.read(last - first)
        source.check(stream)
    index = offset - first
    word = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_$"
    if index >= len(raw) or raw[index] not in word:
        return None
    lo, hi = index, index + 1
    while lo > 0 and raw[lo - 1] in word:
        lo -= 1
    while hi < len(raw) and raw[hi] in word:
        hi += 1
    if hi - lo > 256 or (lo == 0 and first > start) or (hi == len(raw) and last < end):
        return None
    relative = first + lo - start
    if not starts[relative >> 3] & (1 << (relative & 7)):
        return None
    name = raw[lo:hi].decode("ascii")
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", name) else None


def definition_at(source, line, column, units=None):
    """Resolve a simple identifier to a unique declaration in its module."""
    offset = source.byte_offset(line, column)
    try:
        if units is None:
            units = _navigation_units(source)
    except (ValueError, UnicodeError):
        return None
    pos = bisect_right(units, (offset, float("inf"))) - 1
    if pos < 0 or not units[pos][0] <= offset < units[pos][1]:
        return None
    start, end = units[pos]
    try:
        data = _navigation_module(source, start, end)
    except (ValueError, UnicodeError):
        return None
    if data is None:
        return None
    definitions, blocked, references, _module_references = data
    name = _navigation_name(source, start, end, offset, references)
    if name is None or name in blocked:
        return None
    matches = definitions.get(name, ())
    if len(matches) != 1:
        return None
    first_line, first_col = source.coordinate_at_byte(start + matches[0])
    last_line, last_col = source.coordinate_at_byte(start + matches[0] + len(name))
    return dict(name=name, span=dict(startLine=first_line, startColumn=first_col,
                                     endLine=last_line, endColumn=last_col))


def module_reference_at(source, line, column, units=None):
    """Return only a syntactic module-instantiation type at the cursor."""
    offset = source.byte_offset(line, column)
    try:
        if units is None:
            units = _navigation_units(source)
        pos = bisect_right(units, (offset, float("inf"))) - 1
        if pos < 0 or not units[pos][0] <= offset < units[pos][1]:
            return None
        start, end = units[pos]
        data = _navigation_module(source, start, end)
        if data is None:
            return None
        return _navigation_name(source, start, end, offset, data[3])
    except (ValueError, UnicodeError):
        return None
    return None


def definition_in_profile(model, artifact, line, column):
    """Resolve a module instance only when its profile has one definition."""
    from sv_macros import definition as macro_definition
    is_macro, macro = macro_definition(model, artifact, line, column)
    if is_macro:
        return macro
    source = model.sources[artifact]
    try:
        units = model.sv_navigation_units(artifact)
    except (ValueError, UnicodeError):
        return None
    name = module_reference_at(source, line, column, units)
    if name is None:
        return definition_at(source, line, column, units)
    modules, error = model.profile_module_sources(model.profile)
    candidates = modules.get(name, ())
    if error or len(candidates) != 1:
        return None
    target = candidates[0]
    units = model.sv_units(target).get(name, ())
    if len(units) != 1:
        return None
    start, end, _, _ = units[0]
    target_source = model.sources[target]
    with target_source.path.open("rb") as stream:
        target_source.check(stream)
        stream.seek(start)
        prefix = stream.read(min(8192, end - start))
        target_source.check(stream)
    match = re.match(rb"(?:module|macromodule)\s+(?:(?:automatic|static)\s+)?(" +
                     re.escape(name.encode("ascii")) + rb")(?![A-Za-z0-9_$])", prefix)
    if not match:
        return None
    first = target_source.coordinate_at_byte(start + match.start(1))
    last = target_source.coordinate_at_byte(start + match.end(1))
    return dict(name=name, artifactId=target, hash=target_source.hash,
                span=dict(startLine=first[0], startColumn=first[1], endLine=last[0], endColumn=last[1]))


def _parse_unit(index, source, stream, syntax, start, end, line, column, cancel=None):
    # Keep raw buffers and the native syntax tree inside the admission lease.
    with SV_PARSE_BUDGET.reserve(end - start, cancel):
        position = stream.tell()
        try:
            source.check(stream)
            stream.seek(start)
            raw = stream.read(end - start)
            source.check(stream)
        finally:
            stream.seek(position)
        sanitized = _prepare_syntax(raw)
        if sanitized is None:
            index.diagnostics.append(f"Unsupported preprocessing in unit at line {line}")
            return False
        tree = syntax.SyntaxTree.fromText(sanitized.decode("utf8"))
        errors = (str(d.code) for d in tree.diagnostics if d.isError())
        first_error = next(errors, None)
        if first_error is not None:
            index.diagnostics.append(first_error)
            index.diagnostics.extend(errors)
            return False
        index._build(tree, syntax, raw, start, line, column, cancel)
        if cancel is not None and cancel.is_set():
            raise IndexCancelled('SV analysis canceled')
        return True


def _parse_large(index, source, syntax, module_filter=None, unit_ranges=None, cancel=None):
    units = parsed = selected_units = 0
    module_filter = set(module_filter) if module_filter is not None else None
    with source.path.open("rb") as stream:
        source.check(stream)
        ranges = unit_ranges if unit_ranges is not None else _large_units(stream, source, cancel)
        for start, end, line, column in ranges:
            if cancel is not None and cancel.is_set():
                raise IndexCancelled('SV analysis canceled')
            units += 1
            if unit_ranges is None and module_filter is not None and _unit_module_name(stream, start, end) not in module_filter:
                continue
            selected_units += 1
            byte_budget = MAX_SELECTED_UNIT_BYTES if module_filter is not None else MAX_BYTES
            if end - start > byte_budget:
                index.diagnostics.append(f"Compilation unit at line {line} exceeds L1 byte budget ({byte_budget} bytes)")
                continue
            try:
                if _parse_unit(index, source, stream, syntax, start, end, line, column, cancel):
                    parsed += 1
            except NodeBudgetExceeded as exc:
                index.diagnostics.append(str(exc))
                # Once the global node budget is exhausted, parsing later
                # units cannot add useful coverage. Stop reading and building
                # ASTs instead of paying that cost for every remaining unit.
                break
            except (ValueError, RuntimeError, AttributeError, IndexError) as exc:
                index.diagnostics.append(str(exc))
    if not units:
        index.diagnostics.append("No partitionable top-level design unit in large file")
    elif module_filter is not None and not selected_units:
        index.diagnostics.append("Requested module was not found in source")
    if module_filter is not None:
        if parsed == selected_units and selected_units and not index.diagnostics:
            index.parseLevel = "L1-selective"
        elif parsed:
            index.parseLevel = "L1-partial"
    elif parsed:
        index.parseLevel = "L1" if parsed == units and not index.diagnostics else "L1-partial"


def parse(source, *, cancel=None):
    """Parse one indexed file; large files are partitioned at lexical unit boundaries."""
    index = Index(source)
    try:
        import pyslang
        from pyslang import syntax
    except ImportError:
        index.diagnostics.append("Install pyslang==11.0.0 from requirements.txt for L1")
        return index
    index.version = pyslang.__version__
    if source.stamp[2] > MAX_BYTES:
        try:
            _parse_large(index, source, syntax, cancel=cancel)
        except (Changed, OSError, UnicodeError, ValueError) as exc:
            index.diagnostics.append(str(exc))
            if index.nodes:
                index.parseLevel = "L1-partial"
        return index
    with SV_PARSE_BUDGET.reserve(source.stamp[2], cancel):
        with source.path.open("rb") as f:
            source.check(f)
            raw = f.read(MAX_BYTES + 1)
            source.check(f)
        # Preprocessing is disabled to prevent includes from accessing arbitrary paths.
        sanitized = _prepare_syntax(raw)
        if sanitized is None:
            index.diagnostics.append("Preprocessing or non-text input unsupported")
            return index
        try:
            tree = syntax.SyntaxTree.fromText(sanitized.decode("utf8"))
            index.diagnostics.extend(str(d.code) for d in tree.diagnostics if d.isError())
            if not index.diagnostics:
                index._build(tree, syntax, raw, cancel=cancel)
        except (ValueError, RuntimeError, AttributeError, IndexError) as exc:
            index = Index(source)
            index.diagnostics.append(str(exc))
    return index


def parse_module(source, module_name, *, unit_ranges=None, cancel=None):
    """Build a bounded AST index for one named module, skipping unrelated units."""
    if cancel is not None and cancel.is_set():
        raise IndexCancelled('SV analysis canceled')
    index = Index(source)
    try:
        import pyslang
        from pyslang import syntax
    except ImportError:
        index.diagnostics.append("Install pyslang==11.0.0 from requirements.txt for L1")
        return index
    index.version = pyslang.__version__
    try:
        _parse_large(index, source, syntax, {module_name}, unit_ranges, cancel)
        if cancel is not None and cancel.is_set():
            raise IndexCancelled('SV analysis canceled')
    except (Changed, OSError, UnicodeError, ValueError) as exc:
        index.diagnostics.append(str(exc))
        if index.nodes:
            index.parseLevel = "L1-partial"
    return index


def resolve_instance_path(load_module, top_module, path, target_module, expected_parameters,
                          top_parameter_overrides=None):
    """Resolve an explicit instance-name path and validate named port bindings."""
    current, error = load_module(top_module)
    if error:
        return None, error
    parameters, error = current.module_parameters(top_module)
    if error:
        return None, error
    for name, raw in (top_parameter_overrides or {}).items():
        if name not in parameters:
            return None, "top parameter is not declared: " + name
        value = current._const_integer(raw, parameters)
        if value is None:
            return None, "top parameter override is unsupported: " + name
        parameters[name] = value

    current_name = top_module
    for depth, instance_name in enumerate(path):
        candidates = [row for row in current.instances.get(current_name, [])
                      if row["instance"] == instance_name]
        if len(candidates) != 1:
            return None, "instance is missing or ambiguous: " + instance_name
        edge = candidates[0]
        child_name = edge["module"]
        child, error = load_module(child_name)
        if error:
            return None, error
        child_parameters, error = child.module_parameters(child_name)
        if error:
            return None, error
        if edge["parameterMode"] == "unsupported":
            return None, "positional parameter override is unsupported: " + instance_name
        parent_parameters = parameters
        for override in edge["parameterOverrides"]:
            name = override["name"]
            if name not in child_parameters:
                return None, "instance parameter is not declared: " + name
            value = child._const_integer(override["expression"], parent_parameters)
            if value is None:
                return None, "instance parameter expression is unsupported: " + name
            child_parameters[name] = value
        is_target = depth == len(path) - 1
        if is_target:
            if child_name != target_module:
                return None, "instance path ends at " + child_name + ", expected " + target_module
            parameter_mismatch = child_parameters != expected_parameters
            target_ports, error = child.module_ports(child_name, child_parameters)
            if error:
                return None, error
            if edge["connectionMode"] != "named":
                return None, "positional or wildcard port connections are unsupported"
            names = [item["name"] for item in edge["connections"]]
            if len(names) != len(set(names)):
                return None, "duplicate named port connection"
            missing, extra = sorted(set(target_ports) - set(names)), sorted(set(names) - set(target_ports))
            status = "matched" if not missing and not extra and not parameter_mismatch else "mismatch"
            rows = {item["name"]: {"expression": item["expression"],
                    "status": "unconnected" if item["expression"] is None else "connected"}
                    for item in edge["connections"] if item["name"] in target_ports}
            for name in missing:
                rows[name] = {"expression": None, "status": "missing"}
            for name in extra:
                rows[name] = {"expression": next((item["expression"] for item in edge["connections"]
                                                   if item["name"] == name), None), "status": "unknown_port"}
            unconnected = [name for name, row in rows.items() if row["status"] == "unconnected"]
            if unconnected:
                status = "mismatch"
            return {"status": status, "topModule": top_module, "path": list(path),
                    "module": child_name, "instance": instance_name, "parameters": child_parameters,
                    "parameterMismatch": parameter_mismatch,
                    "expectedParameters": dict(expected_parameters),
                    "missingPorts": missing, "extraPorts": extra, "unconnectedPorts": unconnected,
                    "ports": rows}, None
        current, current_name, parameters = child, child_name, child_parameters
    return None, "instance path is empty"
