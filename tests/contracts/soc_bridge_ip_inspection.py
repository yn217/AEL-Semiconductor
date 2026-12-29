"""Read-only, limited source-port inspection for the #192 candidate.

This does not elaborate a SoC or infer protocol behavior. Only literal localparams
and scalar or single packed-range ports are supported by this inspection.
"""
import re

import source_index
import sv_adapter


def inspect_module(path, module, overrides=None):
    index = sv_adapter.parse_module(source_index.open_source(path), module)
    defaults, error = index.module_parameters(module)
    if error:
        return dict(status="unknown", reason=error)
    overrides = overrides or {}
    if any(k not in defaults or type(v) is not int for k, v in overrides.items()):
        return dict(status="unknown", reason="unsupported parameter override")
    parameters = dict(defaults, **overrides)
    ports, error = index.module_ports(module, parameters)
    if error:
        return dict(status="unknown", reason=error)

    # The shared port index retains a range expression but does not expose localparams.
    # Accept literal integer localparams only, using the parser's syntax tree.
    from pyslang import syntax
    # fromFile can retain a cached source buffer across isolated fault injections.
    tree = syntax.SyntaxTree.fromText(path.read_text(encoding="utf8"))
    local = {}
    units = [tree.root] if tree.root.kind.name == "ModuleDeclaration" else tree.root.members
    modules = [m for m in units if m.kind.name == "ModuleDeclaration" and m.header.name.valueText == module]
    if len(modules) != 1:
        return dict(status="unknown", reason="module missing or ambiguous")
    header = modules[0].header.parameters
    for declaration in header.declarations if header else ():
        if (getattr(getattr(declaration, "kind", None), "name", None) != "ParameterDeclaration"
                or declaration.keyword.kind.name != "LocalParamKeyword"):
            continue
        for item in declaration.declarators:
            expr = str(item.initializer.expr).strip() if item.initializer else ""
            if re.fullmatch(r"\d+", expr):
                local[item.name.valueText] = int(expr)
    widths = dict(parameters, **local)
    observed = {}
    for name, port in ports.items():
        width = port["width"]
        if width is None and port.get("widthRange") and not port.get("scalarCheckUnsupported"):
            left, right = (index._const_integer(x, widths) for x in port["widthRange"])
            if left is not None and right is not None:
                width = abs(left - right) + 1
        observed[name] = [port["direction"], width]
    return dict(status="inspected", parameters=parameters, ports=observed)


def check_ports(root, oracle):
    findings, rows = [], []
    for module, expected in oracle["modules"].items():
        path = root / "examples" / module / "rtl" / (module + ".sv")
        for label, overrides, ports in (("default", {}, expected["ports"]),
                                        ("candidate", expected.get("candidateOverrides"), expected.get("candidatePorts"))):
            if ports is None:
                continue
            try:
                result = inspect_module(path, module, overrides)
            except (OSError, ValueError, ImportError, AttributeError) as error:
                result = dict(status="unknown", reason=str(error))
            if result["status"] != "inspected":
                findings.append(f"ip_inspection_unknown:{module}:{label}")
                rows.append(dict(module=module, mode=label, **result))
                continue
            want_params = dict(expected["parameters"], **(overrides or {}))
            if result["parameters"] != want_params:
                findings.append(f"ip_parameters_mismatch:{module}:{label}")
            observed = {name: result["ports"].get(name) for name in ports}
            for name, want in ports.items():
                if observed[name] != want:
                    findings.append(f"ip_port_mismatch:{module}:{label}:{name}")
            rows.append(dict(module=module, mode=label, parameters=result["parameters"], ports=observed))
    return dict(oracleId=oracle["id"], findings=findings, modules=rows,
                scope="source ports only; no integration elaboration or protocol execution")
