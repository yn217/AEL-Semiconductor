"""RTL intent extraction: target/candidate contract checks (docs/84 7.1) and
implementation-derived behavior candidates from SystemVerilog syntax (docs/84 7.2).
"""

from sael.project.resources import RESOURCE_ROOT
import json
from pathlib import Path

SCOPE_KEYS = ("blackbox", "encrypted", "unexpandedGenerate", "dynamicCall")
_validator = None


def _schema_errors(obj):
    global _validator
    if _validator is None:
        from jsonschema import Draft202012Validator
        path = RESOURCE_ROOT / "contracts" / "schemas" / "rtl-intent-extraction-candidate.schema.json"
        _validator = Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))
    return [e.message for e in _validator.iter_errors(obj)]


def check_target(target):
    errors = _schema_errors(target)
    if errors:
        return errors
    if target["parseLevel"] == "elaborated":
        if "elaboratedIrRef" not in target:
            errors.append("elaborated target requires elaboratedIrRef")
        if not target["instanceRef"]:
            errors.append("elaborated target requires instanceRef")
        for sym in target["symbolRefs"]:
            if sym["widthSource"] == "unknown" and sym["width"] is not None:
                errors.append(f"width without a source must be null: {sym['name']}")
            if sym["widthSource"] != "unknown" and sym["width"] is None:
                errors.append(f"width source requires a width: {sym['name']}")
        return errors
    if "elaboratedIrRef" in target:
        errors.append("elaboratedIrRef is only valid for elaborated parseLevel")
    if target["instanceRef"] is not None:
        errors.append("syntax-level target must not infer instanceRef")
    for sym in target["symbolRefs"]:
        if sym["widthSource"] == "elaborated":
            errors.append(f"syntax-level target must not claim elaborated width: {sym['name']}")
        if sym["widthSource"] == "unknown" and sym["width"] is not None:
            errors.append(f"width without a source must be null: {sym['name']}")
        if sym["widthSource"] == "syntax_literal" and sym["width"] is None:
            errors.append(f"syntax_literal width is missing: {sym['name']}")
    return errors


def check_candidate(candidate, target):
    errors = _schema_errors(candidate)
    if errors:
        return errors
    gaps = [k for k in SCOPE_KEYS if target["coveredScope"][k] != "absent"]
    if candidate["parseQuality"] == "complete" and (target["parseLevel"] != "elaborated" or gaps):
        errors.append("complete parseQuality requires elaborated target with no uncovered scope")
    if gaps and not candidate["limitations"]:
        errors.append("target scope " + ",".join(gaps) + " must appear in limitations")
    for span in candidate["sourceSpans"]:
        if span["snapshotId"] != target["snapshotId"]:
            errors.append("sourceSpan snapshotId differs from target snapshotId")
        if span["byteEnd"] <= span["byteStart"]:
            errors.append("sourceSpan has empty or reversed range")
    return errors


def select_input(targets):
    targets = list(targets)
    if len({(t.get("snapshotId"), t.get("profileId")) for t in targets}) > 1:
        raise ValueError("targets belong to different snapshots or profiles")
    elaborated = [t for t in targets if t["parseLevel"] == "elaborated"]
    return elaborated or targets


# Candidates are RTL observations, never specification truth. Guard evaluation,
# spec comparison and classification stay conservative: anything that cannot be
# established from syntax plus approved evidence is reported as unknown.
import itertools
import re

import sv_adapter

ORIGIN = "rtl_observation"
COMPARISON_RESULTS = ("matches_candidate", "diff_candidate", "no_spec_found",
                      "incomplete_search", "unknown")
DIFF_CLASSIFICATION_CANDIDATES = ("spec_gap", "rtl_defect", "interpretation_difference")
MAX_TRUTH_TABLE_SIGNALS = 10
_RESET_NAME = re.compile(r"(^|_)(rst|reset|clr|clear)(_|n|$)|rstn|resetn", re.I)
_ERROR_NAME = re.compile(r"err|fault|overflow|underflow|invalid", re.I)
_ERROR_TASKS = ("$error", "$fatal", "$warning")


class _Unsupported(Exception):
    pass


# ---------------------------------------------------------------- evaluator
_TOKEN = re.compile(r"\s*(?:(\d*'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+)|(\d[\d_]*)|"
                    r"(\$?[A-Za-z_][A-Za-z0-9_$]*)|(\|\||&&|==|!=|<=|>=|<<|>>|[-+*/%<>!~?:()&|^,]))")
_BASES = {"b": 2, "o": 8, "d": 10, "h": 16}


def _tokens(text):
    position, result = 0, []
    text = text.strip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise _Unsupported(text[position:position + 8])
        result.append(match.group(match.lastindex))
        position = match.end()
    return result


class _Parser:
    def __init__(self, text, env, strict_bool):
        self.tokens, self.index = _tokens(text), 0
        self.env, self.strict, self.names = env, strict_bool, set()

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def take(self, expected=None):
        token = self.peek()
        if token is None or (expected and token != expected):
            raise _Unsupported("syntax")
        self.index += 1
        return token

    def forbid(self):
        if self.strict:
            raise _Unsupported("non-boolean operator")

    def parse(self):
        value = self.ternary()
        if self.peek() is not None:
            raise _Unsupported("trailing")
        return value

    def ternary(self):
        cond = self.binary(0)
        if self.peek() == "?":
            self.forbid()
            self.take()
            a = self.ternary()
            self.take(":")
            b = self.ternary()
            return a if cond else b
        return cond

    _LEVELS = (("||",), ("&&",), ("==", "!="), ("<", "<=", ">", ">="), ("+", "-"), ("*", "/", "%"))

    def binary(self, level):
        if level == len(self._LEVELS):
            return self.unary()
        left = self.binary(level + 1)
        while self.peek() in self._LEVELS[level]:
            op = self.take()
            if op not in ("||", "&&", "==", "!="):
                self.forbid()
            right = self.binary(level + 1)
            if op == "||":
                left = int(bool(left) or bool(right))
            elif op == "&&":
                left = int(bool(left) and bool(right))
            elif op == "==":
                left = int(left == right)
            elif op == "!=":
                left = int(left != right)
            elif op == "<":
                left = int(left < right)
            elif op == "<=":
                left = int(left <= right)
            elif op == ">":
                left = int(left > right)
            elif op == ">=":
                left = int(left >= right)
            elif op == "+":
                left = left + right
            elif op == "-":
                left = left - right
            elif op == "*":
                left = left * right
            else:
                if right == 0:
                    raise _Unsupported("division by zero")
                left = left // right if op == "/" else left % right
        return left

    def unary(self):
        token = self.peek()
        if token == "!":
            self.take()
            return int(not self.unary())
        if token == "-":
            self.forbid()
            self.take()
            return -self.unary()
        return self.primary()

    def primary(self):
        token = self.take()
        if token == "(":
            value = self.ternary()
            self.take(")")
            return value
        if token[0].isdigit() and "'" not in token:
            self.forbid_wide(int(token.replace("_", "")))
            return int(token.replace("_", ""))
        if "'" in token:
            _, base = token.split("'", 1)
            base = base.lstrip("sS")
            body = base[1:].replace("_", "")
            if re.search(r"[xXzZ?]", body):
                raise _Unsupported("four-state literal")
            value = int(body, _BASES[base[0].lower()])
            self.forbid_wide(value)
            return value
        if token == "$clog2":
            self.forbid()
            self.take("(")
            value = self.ternary()
            self.take(")")
            return max(value - 1, 0).bit_length()
        if re.match(r"[A-Za-z_]", token):
            if self.peek() == "'":
                raise _Unsupported("cast")
            self.names.add(token)
            if token not in self.env:
                raise _Unsupported("unresolved " + token)
            value = self.env[token]
            if self.strict and value not in (0, 1):
                raise _Unsupported("non-boolean value")
            return value
        raise _Unsupported(token)

    def forbid_wide(self, value):
        if self.strict and value not in (0, 1):
            raise _Unsupported("non-boolean literal")


def evaluate(text, env=None, *, strict_bool=False):
    """Return an int, or None when the text is outside the supported subset or unresolved."""
    try:
        return _Parser(text, env or {}, strict_bool).parse()
    except (_Unsupported, ValueError, RecursionError):
        return None


def free_names(text):
    """Identifier names in a boolean-only expression, or None when unsupported."""
    names = set()
    try:
        tokens = _tokens(text)
    except _Unsupported:
        return None
    for token in tokens:
        if re.match(r"[A-Za-z_]", token):
            names.add(token)
        elif token.startswith("$") or token in ("?", ":", "<", "<=", ">", ">=", "+", "-", "*", "/", "%", "~", "&", "|", "^", ",", "<<", ">>"):
            return None
        elif token[0].isdigit() or token[0] == "'":
            continue
    return names


def boolean_equivalent(left, right):
    """True/False when two boolean-only expressions agree on every input, else None."""
    a, b = free_names(left), free_names(right)
    if a is None or b is None:
        return None
    names = sorted(a | b)
    if len(names) > MAX_TRUTH_TABLE_SIGNALS:
        return None
    for bits in itertools.product((0, 1), repeat=len(names)):
        env = dict(zip(names, bits))
        x, y = evaluate(left, env, strict_bool=True), evaluate(right, env, strict_bool=True)
        if x is None or y is None:
            return None
        if bool(x) != bool(y):
            return False
    return True


def _normalize(text):
    return re.sub(r"\s+", "", text or "")


# ---------------------------------------------------------------- extraction
class _Source:
    def __init__(self, text):
        self.raw = text.encode("utf8")
        self.starts = [0] + [i + 1 for i, byte in enumerate(self.raw) if byte == 10]

    def position(self, offset):
        line = max(i for i, start in enumerate(self.starts) if start <= offset) if offset else 0
        column = len(self.raw[self.starts[line]:offset].decode("utf8", "replace")) + 1
        return line + 1, column

    def span(self, node):
        return self.byte_span(node.sourceRange.start.offset, node.sourceRange.end.offset)

    def byte_span(self, start, end):
        (a, b), (c, d) = self.position(start), self.position(end)
        return dict(startByte=start, endByte=end, startLine=a, startColumn=b, endLine=c, endColumn=d)

    def text(self, node):
        return self.raw[node.sourceRange.start.offset:node.sourceRange.end.offset].decode("utf8", "replace")


def _identifiers(node, syntax):
    names = []
    def visit(item):
        if hasattr(item, "rawText") and not isinstance(item, syntax.SyntaxNode) \
                and item.kind.name == "Identifier":
            names.append(item.valueText)
    node.visit(visit)
    return names


def _children(node, syntax):
    return [c for c in node if isinstance(c, syntax.SyntaxNode)]


def _unique(items):
    return list(dict.fromkeys(items))


class _Extractor:
    def __init__(self, text, module, syntax, parameters):
        self.src, self.module, self.syntax = _Source(text), module, syntax
        self.name = sv_adapter._name(module, "ModuleDeclaration") or "?"
        self.limitations, self.candidates, self.instances, self.uncovered = [], [], [], []
        self.params = {}
        self.outputs = set()
        self.overrides = dict(parameters or {})
        self.block_number = 0

    # -- module-level facts
    def collect_declarations(self):
        syntax = self.syntax
        found = []
        def visit(node):
            if isinstance(node, syntax.SyntaxNode) and node.kind.name == "ParameterDeclaration":
                found.append(node)
        self.module.visit(visit)
        for decl in found:
            for declarator in decl.declarators:
                name = declarator.name.valueText
                initial = getattr(declarator, "initializer", None)
                self.params[name] = self.src.text(initial.expr) if initial is not None else None
        header = getattr(self.module, "header", None)
        ports = getattr(getattr(header, "ports", None), "ports", None) or ()
        for port in ports:
            if not isinstance(port, syntax.SyntaxNode):
                continue
            if self.src.text(port).lstrip().startswith("output"):
                for name in _identifiers(port, syntax)[-1:]:
                    self.outputs.add(name)
        env = {}
        for _ in range(len(self.params) + 1):
            for name, expression in self.params.items():
                if name in self.overrides:
                    env[name] = self.overrides[name]
                elif expression is not None and name not in env:
                    value = evaluate(expression, env)
                    if value is not None:
                        env[name] = value
        env.update({k: v for k, v in self.overrides.items() if k in self.params})
        self.env = env
        self.unresolved_params = sorted(set(self.params) - set(env))

    def run(self):
        syntax = self.syntax
        self.collect_declarations()
        for member in self.module.members:
            kind = member.kind.name
            if kind in ("AlwaysFFBlock", "AlwaysCombBlock", "AlwaysLatchBlock", "AlwaysBlock"):
                self.block_number += 1
                self.always(member, kind)
            elif kind == "ContinuousAssign":
                self.block_number += 1
                self.continuous(member)
            elif kind == "HierarchyInstantiation":
                for name in _identifiers(member, syntax)[:1]:
                    self.instances.append(dict(module=name, span=self.src.span(member),
                                               extracted=False,
                                               limitation="instance contents are not extracted (blackbox or not elaborated)"))
            elif kind in ("GenerateRegion", "IfGenerate", "LoopGenerate", "CaseGenerate"):
                self.uncovered.append(dict(kind="unexpanded_generate", span=self.src.span(member)))
            elif kind in ("InitialBlock", "FinalBlock"):
                self.uncovered.append(dict(kind=kind, span=self.src.span(member),
                                           note="not an implementation behavior source"))
            elif kind in ("FunctionDeclaration", "TaskDeclaration"):
                self.uncovered.append(dict(kind=kind + "Body", span=self.src.span(member),
                                           note="body not expanded; calls are recorded as effects"))
        if self.instances:
            self.limitations.append("instances_not_extracted")
        if any(u["kind"] == "unexpanded_generate" for u in self.uncovered):
            self.limitations.append("unexpanded_generate")
        if self.unresolved_params:
            self.limitations.append("unresolved_parameters:" + ",".join(self.unresolved_params))

    # -- always blocks
    def always(self, node, kind):
        syntax = self.syntax
        statement = node.statement
        timing = dict(kind="combinational", visibility="same_evaluation")
        if kind == "AlwaysLatchBlock":
            timing = dict(kind="latch", visibility="level_sensitive")
        edges = []
        if statement.kind.name == "TimingControlStatement":
            control = self.src.text(statement.timingControl)
            edges = re.findall(r"(posedge|negedge)\s+([A-Za-z_][\w$]*)", control)
            if edges:
                timing = dict(kind="sequential", clock=edges[0][1], edge=edges[0][0],
                              asyncSignals=[e[1] for e in edges[1:]],
                              visibility="next_clock_edge_for_nba")
            elif kind == "AlwaysFFBlock":
                timing = dict(kind="sequential", clock=None, visibility="next_clock_edge_for_nba")
            statement = statement.statement
        elif kind == "AlwaysFFBlock":
            timing = dict(kind="sequential", clock=None, visibility="next_clock_edge_for_nba")
        elif kind == "AlwaysBlock":
            self.limitations.append("always_without_timing_control")
        ctx = dict(timing=timing, block=self.block_number, blockKind=kind)
        self.walk(statement, [], ctx)

    def continuous(self, node):
        ctx = dict(timing=dict(kind="combinational", visibility="same_evaluation"),
                   block=self.block_number, blockKind="ContinuousAssign")
        for child in _children(node, self.syntax):
            if child.kind.name.endswith("AssignmentExpression"):
                self.assignment(child, [], ctx)
            elif child.kind.name == "SeparatedList" or True:
                for inner in _children(child, self.syntax):
                    if inner.kind.name.endswith("AssignmentExpression"):
                        self.assignment(inner, [], ctx)

    # -- statements
    def guard_entry(self, node, text, polarity, origin, order, chain, evaluable=True):
        return dict(expr=text, polarity=polarity, origin=origin, order=order, chain=chain,
                    span=self.src.span(node) if node is not None else None, evaluable=evaluable)

    def walk(self, node, guards, ctx):
        syntax = self.syntax
        if node is None:
            return
        kind = node.kind.name
        if kind in ("SequentialBlockStatement", "ParallelBlockStatement"):
            for item in node.items:
                if isinstance(item, syntax.SyntaxNode):
                    self.walk(item, guards, ctx)
        elif kind == "TimingControlStatement":
            self.limitations.append("nested_timing_control")
            self.walk(node.statement, guards, ctx)
        elif kind == "ConditionalStatement":
            self.conditional(node, guards, ctx)
        elif kind == "CaseStatement":
            self.case(node, guards, ctx)
        elif kind == "ExpressionStatement":
            self.expression_statement(node.expr, guards, ctx)
        elif kind in ("ForLoopStatement", "LoopStatement", "DoWhileStatement", "ForeachLoopStatement"):
            self.limitations.append("loop_not_unrolled")
            loop = self.guard_entry(node, "<loop iteration>", "true", "loop", 0,
                                    node.sourceRange.start.offset, evaluable=False)
            body = getattr(node, "statement", None)
            self.walk(body, guards + [loop], ctx)
        elif kind not in ("EmptyStatement", "ReturnStatement"):
            self.limitations.append("statement_not_extracted:" + kind)

    def conditional(self, node, guards, ctx):
        chain, order = node.sourceRange.start.offset, 0
        previous = []
        current = node
        while current is not None and current.kind.name == "ConditionalStatement":
            predicate = current.predicate
            text = self.src.text(predicate)
            qualifier = getattr(current, "uniqueOrPriority", None)
            if qualifier is not None and getattr(qualifier, "rawText", ""):
                self.limitations.append("qualified_if:" + qualifier.rawText)
            origin = "if" if order == 0 else "else_if"
            negated = [dict(e, polarity="false", origin="preceding_condition_negated") for e in previous]
            entry = self.guard_entry(predicate, text, "true", origin, order, chain)
            self.walk(current.statement, guards + negated + [entry], ctx)
            previous.append(dict(entry))
            order += 1
            clause = current.elseClause
            if clause is None:
                return
            current = clause.clause
            if current is not None and current.kind.name != "ConditionalStatement":
                negated = [dict(e, polarity="false", origin="preceding_condition_negated") for e in previous]
                final = self.guard_entry(clause, "else", "true", "else", order, chain)
                final["expr"] = "1"
                self.walk(current, guards + negated + [final], ctx)
                return

    def case(self, node, guards, ctx):
        syntax = self.syntax
        chain = node.sourceRange.start.offset
        selector = self.src.text(node.expr)
        keyword = node.caseKeyword.rawText
        wildcard = keyword in ("casez", "casex")
        qualifier = getattr(node, "uniqueOrPriority", None)
        if qualifier is not None and getattr(qualifier, "rawText", ""):
            self.limitations.append("qualified_case:" + qualifier.rawText)
        items = [item for item in node.items if isinstance(item, syntax.SyntaxNode)]
        entries = []
        for order, item in enumerate(items):
            if item.kind.name == "DefaultCaseItem":
                entry = self.guard_entry(item, "default", "true", "case_default", order, chain)
                entry["expr"] = "1"
                token = item.defaultKeyword.range
                entry["span"] = self.src.byte_span(token.start.offset, token.end.offset)
            else:
                expressions = [e for e in item.expressions if isinstance(e, syntax.SyntaxNode)]
                values = [self.src.text(e) for e in expressions]
                if wildcard:
                    text = " || ".join(f"({selector}) ?= ({v})" for v in values)
                else:
                    text = " || ".join(f"({selector}) == ({v})" for v in values)
                entry = self.guard_entry(item, text, "true", "case_item", order, chain,
                                         evaluable=not wildcard)
                if expressions:
                    entry["span"] = self.src.byte_span(expressions[0].sourceRange.start.offset,
                                                        expressions[-1].sourceRange.end.offset)
                entry["selectorSpan"] = self.src.span(node.expr)
            entries.append(entry)
        previous = []
        for item, entry in zip(items, entries):
            # A default matches only when no explicit case item matches, even
            # when the default appears first in the source.
            excluded = ([e for e in entries if e["origin"] == "case_item"]
                        if entry["origin"] == "case_default" else previous)
            negated = [dict(e, polarity="false", origin="preceding_condition_negated") for e in excluded]
            self.walk(item.clause, guards + negated + [entry], ctx)
            if entry["origin"] == "case_item":
                previous.append(entry)
        if not any(e["origin"] == "case_default" for e in entries):
            self.limitations.append("case_without_default")

    def expression_statement(self, expression, guards, ctx):
        kind = expression.kind.name
        if kind.endswith("AssignmentExpression"):
            self.assignment(expression, guards, ctx)
        elif kind == "InvocationExpression":
            self.effect(expression, guards, ctx)
        else:
            self.limitations.append("expression_not_extracted:" + kind)

    # -- candidates
    def compose(self, guards):
        parts, evaluations = [], []
        for entry in guards:
            text = entry["expr"]
            parts.append(f"!({text})" if entry["polarity"] == "false" else f"({text})")
            value = evaluate(text, self.env) if entry["evaluable"] else None
            if value is None:
                evaluations.append(None)
            else:
                evaluations.append(bool(value) != (entry["polarity"] == "false"))
        if not guards:
            return dict(text="1", evaluation="true", priorityBasis="none", entries=[])
        if any(e is False for e in evaluations):
            state = "false"
        elif all(e is True for e in evaluations):
            state = "true"
        else:
            state = "unknown"
        return dict(text=" && ".join(parts), evaluation=state, priorityBasis="source_order",
                    entries=[dict(e, id=f"g{i}") for i, e in enumerate(guards)])

    def assignment(self, node, guards, ctx):
        syntax = self.syntax
        kind = node.kind.name
        left, right = node.left, node.right
        write = (_identifiers(left, syntax) or ["?"])[0]
        reads = _unique(_identifiers(right, syntax) + _identifiers(left, syntax)[1:])
        guard_names = _unique(n for e in guards if e["evaluable"] for n in
                              re.findall(r"[A-Za-z_][\w$]*", e["expr"]))
        timing = dict(ctx["timing"])
        limitations = []
        if ctx["timing"]["kind"] == "sequential":
            if kind == "NonblockingAssignmentExpression":
                timing["assignment"] = "nba"
            else:
                timing["assignment"] = "blocking_in_sequential"
                timing["visibility"] = "same_evaluation_inside_block"
                limitations.append("blocking assignment inside clocked block")
        elif kind == "NonblockingAssignmentExpression":
            timing["assignment"] = "nba_in_non_sequential"
            limitations.append("nonblocking assignment outside a clocked block")
        else:
            timing["assignment"] = "blocking" if kind != "AssignmentExpression" or ctx["blockKind"] != "ContinuousAssign" else "continuous"
        value_text = self.src.text(right)
        composed = self.compose(guards)
        if composed["evaluation"] == "unknown":
            limitations.append("guard_unevaluable")
        if any(e["origin"] == "loop" for e in guards):
            limitations.append("loop_not_unrolled")
        tags = []
        role = "state_update" if timing["kind"] == "sequential" else (
            "output" if write in self.outputs else "combinational_value")
        if timing["kind"] == "latch":
            role = "state_update"
        if _normalize(value_text) == _normalize(self.src.text(left)):
            role = "hold"
        reset = self.reset_basis(guards, ctx, value_text)
        if reset and role != "hold":
            role = "reset"
            tags.append(reset)
            if reset == "reset_candidate_by_name":
                limitations.append("reset identified by name and constant value, not by specification")
        if _ERROR_NAME.search(write):
            tags.append("error_branch_candidate")
            limitations.append("error semantics guessed from signal name")
        params = sorted(n for n in set(reads + guard_names) if n in self.params)
        if params:
            tags.append("parameter_dependent")
        if composed["evaluation"] == "false":
            limitations.append("guard evaluates false under current parameters; unreachable here")
        spans = [dict(role="assignment", **self.src.span(node))]
        spans += [dict(role="guard", guardId=e["id"], **e["span"]) for e in composed["entries"] if e["span"]]
        spans += [dict(role="guard_selector", guardId=e["id"], **e["selectorSpan"])
                  for e in composed["entries"] if e.get("selectorSpan")]
        self.candidates.append(dict(
            id=f"rtl:{self.name}:{node.sourceRange.start.offset}", origin=ORIGIN, role=role, tags=tags,
            module=self.name, block=ctx["block"], blockKind=ctx["blockKind"],
            guardRefs=composed["entries"], composedGuard=dict(text=composed["text"],
                evaluation=composed["evaluation"], priorityBasis=composed["priorityBasis"]),
            readRefs=_unique(reads + guard_names), writeRefs=[write], effectRefs=[],
            assignedValue=value_text, parameterRefs=params, timing=timing, sourceSpans=spans,
            parseQuality="L1", limitations=limitations + ["dynamic propagation and protocol intent not asserted"],
            matchedRequirementRefs=[]))

    def reset_basis(self, guards, ctx, value_text):
        if not guards or guards[0]["origin"] != "if":
            return None
        names = set(re.findall(r"[A-Za-z_][\w$]*", guards[0]["expr"]))
        if names & set(ctx["timing"].get("asyncSignals", ())):
            return "reset_by_sensitivity_list"
        constant = evaluate(value_text, self.env) is not None or re.fullmatch(r"'[01]", value_text.strip())
        if constant and any(_RESET_NAME.search(n) for n in names) and len(guards) == 1:
            return "reset_candidate_by_name"
        return None

    def effect(self, node, guards, ctx):
        callee = self.src.text(node.left)
        composed = self.compose(guards)
        is_error = callee in _ERROR_TASKS
        limitations = ["call body not expanded"] if not callee.startswith("$") else []
        self.candidates.append(dict(
            id=f"rtl:{self.name}:{node.sourceRange.start.offset}", origin=ORIGIN,
            role="error_branch" if is_error else "side_effect", tags=[],
            module=self.name, block=ctx["block"], blockKind=ctx["blockKind"],
            guardRefs=composed["entries"], composedGuard=dict(text=composed["text"],
                evaluation=composed["evaluation"], priorityBasis=composed["priorityBasis"]),
            readRefs=_unique(_identifiers(node.arguments, self.syntax)) if getattr(node, "arguments", None) else [],
            writeRefs=[], effectRefs=[callee], assignedValue=None, parameterRefs=[],
            timing=dict(ctx["timing"]),
            sourceSpans=[dict(role="effect", **self.src.span(node))]
            + [dict(role="guard", guardId=e["id"], **e["span"]) for e in composed["entries"] if e["span"]]
            + [dict(role="guard_selector", guardId=e["id"], **e["selectorSpan"])
               for e in composed["entries"] if e.get("selectorSpan")],
            parseQuality="L1", limitations=limitations + ["dynamic propagation and protocol intent not asserted"],
            matchedRequirementRefs=[]))


def extract(text, *, snapshot_id=None, profile_id=None, module=None, parameters=None, spec=None,
            budget=None, resume=None):
    if isinstance(text, dict):
        from rtl_intent_workbench import extract_sources
        return extract_sources(text, snapshot_id, profile_id, spec=spec, budget=budget, resume=resume)
    return _extract_text(text, snapshot_id=snapshot_id, profile_id=profile_id, module=module,
                         parameters=parameters)


def _extract_text(text, *, snapshot_id=None, profile_id=None, module=None, parameters=None):
    """Extract candidates per module. Never raises for bad input; reports diagnostics instead."""
    result = dict(origin=ORIGIN, snapshotId=snapshot_id, profileId=profile_id, targets=[],
                  candidates=[], diagnostics=[], parseLevel="L0", complete=False)
    try:
        from pyslang import syntax
    except ImportError:
        result["diagnostics"].append("Install pyslang==11.0.0 from requirements.txt for L1")
        return result
    raw = text.encode("utf8")
    prepared = sv_adapter._prepare_syntax(raw)
    if prepared is None:
        result["diagnostics"].append("Preprocessing or non-text input unsupported")
        return result
    try:
        tree = syntax.SyntaxTree.fromText(prepared.decode("utf8"))
    except (ValueError, RuntimeError) as exc:
        result["diagnostics"].append(str(exc))
        return result
    errors = [str(d.code) for d in tree.diagnostics if d.isError()]
    if errors:
        result["diagnostics"].extend(errors)
        return result
    modules = []
    def find(node):
        if isinstance(node, syntax.SyntaxNode) and node.kind.name == "ModuleDeclaration":
            modules.append(node)
    tree.root.visit(find)
    if module is not None:
        modules = [m for m in modules if sv_adapter._name(m, "ModuleDeclaration") == module]
        if not modules:
            result["diagnostics"].append(f"module {module} not found")
            return result
    if not modules:
        result["diagnostics"].append("no module declaration found")
        return result
    result["parseLevel"] = "L1"
    for node in modules:
        extractor = _Extractor(text, node, syntax, parameters)
        extractor.run()
        limitations = _unique(extractor.limitations)
        target = dict(snapshotId=snapshot_id, profileId=profile_id, instanceRef=None,
                      module=extractor.name, parseLevel="L1",
                      coveredScope=dict(parameters=dict(extractor.env), instances=extractor.instances,
                                        uncovered=extractor.uncovered),
                      limitations=limitations,
                      sequential=[c["id"] for c in extractor.candidates if c["timing"]["kind"] == "sequential"],
                      combinational=[c["id"] for c in extractor.candidates if c["timing"]["kind"] != "sequential"],
                      complete=not (extractor.instances or extractor.uncovered or extractor.unresolved_params
                                    or any(not l.startswith("case_without_default") for l in limitations)))
        result["targets"].append(target)
        result["candidates"].extend(extractor.candidates)
    result["complete"] = all(t["complete"] for t in result["targets"])
    return result


def validate_evidence(candidate, sources, snapshot_id, profile_id=None):
    from rtl_intent_workbench import validate_evidence as validate
    return validate(candidate, sources, snapshot_id, profile_id=profile_id)


# ---------------------------------------------------------------- reverse lookup
def candidates_at(result, offset):
    """Candidates whose assignment or guard span covers a byte offset (RTL-D06)."""
    hits = []
    for candidate in result["candidates"]:
        for span in candidate["sourceSpans"]:
            if span["startByte"] <= offset < span["endByte"]:
                hits.append(dict(candidateId=candidate["id"], spanRole=span["role"],
                                 guardId=span.get("guardId")))
    return hits


def spans_for_condition(result, condition):
    """Source spans of guard entries whose text matches a condition (whitespace-insensitive)."""
    wanted = _normalize(condition)
    found = []
    for candidate in result["candidates"]:
        for entry in candidate["guardRefs"]:
            if entry["span"] and _normalize(entry["expr"]) == wanted:
                found.append(dict(candidateId=candidate["id"], guardId=entry["id"], span=entry["span"]))
    return found


# ---------------------------------------------------------------- comparison
def _approved(expectation):
    return expectation.get("approved") is True and bool(expectation.get("evidenceRef"))


def _guard_relation(candidate_guard, expected_guard):
    """'same', 'different' or 'unknown' without assuming equivalence beyond proof."""
    if candidate_guard["evaluation"] == "unknown" and candidate_guard["text"] == "":
        return "unknown"
    equivalent = boolean_equivalent(candidate_guard["text"], expected_guard)
    if equivalent is True:
        return "same"
    if equivalent is False:
        return "different"
    if _normalize(candidate_guard["text"]) == _normalize(expected_guard):
        return "same"
    return "unknown"


def _value_relation(candidate_value, expected_value):
    if _normalize(candidate_value) == _normalize(expected_value):
        return "same"
    equivalent = boolean_equivalent(candidate_value, expected_value)
    if equivalent is not None:
        return "same" if equivalent else "different"
    simple = re.compile(r"[\w']+")
    if simple.fullmatch(_normalize(candidate_value)) and simple.fullmatch(_normalize(expected_value)):
        return "different"
    return "unknown"


def compare_with_spec(result, expectations, *, search_complete=True):
    """Compare candidates with approved spec expectations only; never alters the spec.

    A diff is a candidate for human triage (spec gap / RTL defect / interpretation
    difference); adopting anything into the spec is a separate design_proposal (79).
    """
    expectations = list(expectations or [])
    approved = [e for e in expectations if _approved(e)]
    ignored = [dict(id=e.get("id"), reason="not approved or no evidenceRef") for e in expectations
               if not _approved(e)]
    rows = []
    for candidate in result["candidates"]:
        written = set(candidate["writeRefs"]) | set(candidate["effectRefs"])
        related = [e for e in approved if e.get("signal") in written]
        row = dict(candidateId=candidate["id"], result="unknown", expectationRefs=[],
                   classificationCandidates=[], classification=None, specChange=None,
                   adoption="separate design_proposal (79); not performed", reasons=[])
        if not related:
            incomplete = (not search_complete or result["parseLevel"] != "L1"
                          or not result["complete"])
            row["result"] = "incomplete_search" if incomplete else "no_spec_found"
            if incomplete:
                row["reasons"].append("spec search or extraction scope incomplete")
            rows.append(row)
            continue
        verdicts = []
        for expectation in related:
            relation = []
            if expectation.get("guard") is not None:
                relation.append(_guard_relation(candidate["composedGuard"], expectation["guard"]))
            if expectation.get("value") is not None and candidate["assignedValue"] is not None:
                relation.append(_value_relation(candidate["assignedValue"], expectation["value"]))
            if not relation or "unknown" in relation and "different" not in relation:
                verdict = "unknown"
            elif "different" in relation:
                verdict = "different"
            else:
                verdict = "same"
            verdicts.append((expectation, verdict))
        row["expectationRefs"] = [e.get("evidenceRef") for e, _ in verdicts]
        kinds = {v for _, v in verdicts}
        if "same" in kinds:
            row["result"] = "matches_candidate"
            candidate["matchedRequirementRefs"] = _unique(
                e.get("id") for e, v in verdicts if v == "same")
        elif kinds == {"different"} or kinds == {"different", "unknown"}:
            row["result"] = "diff_candidate"
            row["classificationCandidates"] = list(DIFF_CLASSIFICATION_CANDIDATES)
        else:
            row["reasons"].append("guard or value not comparable from syntax")
        rows.append(row)
    return dict(comparisons=rows, ignoredExpectations=ignored)
