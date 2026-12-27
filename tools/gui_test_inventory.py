"""Capture Python test assertions and skip markers for GUI regression comparisons."""
import argparse
import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(nodes):
    text = "\n".join(ast.dump(n, include_attributes=False) for n in nodes)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inventory(paths, root=ROOT):
    root = Path(root).resolve()
    files = set()
    for name in paths:
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Test path outside inventory root")
        if path.is_dir():
            files.update(path.rglob("test_*.py"))
            files.update(path.rglob("*.test.mjs"))
            files.update(path.rglob("*.test.js"))
        elif path.is_file() and path.suffix in (".py", ".mjs", ".js"):
            files.add(path)
        else:
            raise ValueError("Test source path required")
    result = {}
    for path in sorted(files):
        if not path.resolve().is_relative_to(root):
            raise ValueError("Test source outside inventory root")
        source = path.read_text(encoding="utf-8-sig")
        if path.suffix in (".mjs", ".js"):
            # JavaScript is tracked at file granularity, including helper assertions.
            # A changed digest requires review without guessing whether it weakened a test.
            key = path.relative_to(root).as_posix()
            result[key] = dict(sourceDigest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
                               skip=bool(re.search(r"\b(?:test|it|describe)\.skip\s*\(", source)),
                               expectedFailure=bool(re.search(r"\b(?:test|it)\.todo\s*\(", source)))
            continue
        tree = ast.parse(source, filename=str(path))
        helpers = [node for node in tree.body if not isinstance(
            node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]
        helpers.extend(node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and not node.name.startswith("test"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                helpers.extend(child for child in node.body if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and not child.name.startswith("test"))
        fixture_digest = digest(helpers)
        def collect(nodes, prefix="", inherited=()):
            for node in nodes:
                if isinstance(node, ast.ClassDef):
                    collect(node.body, prefix + node.name + ".", inherited + tuple(node.decorator_list))
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                    decorators = inherited + tuple(node.decorator_list)
                    names = [ast.unparse(d) for d in decorators]
                    assertions = [n for n in ast.walk(node) if isinstance(n, ast.Assert) or
                                  isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                                  and n.func.attr.startswith("assert")]
                    key = path.relative_to(root).as_posix() + "::" + prefix + node.name
                    result[key] = dict(skip=any("skip" in n for n in names),
                                       expectedFailure=any("xfail" in n or "expectedFailure" in n for n in names),
                                       assertionDigest=digest(assertions), fixtureDigest=digest(decorators),
                                       helperDigest=fixture_digest)
        collect(tree.body)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    print(json.dumps(inventory(args.paths), ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
