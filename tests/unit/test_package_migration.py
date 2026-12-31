"""DIR-03 regression: entry points, legacy import compatibility, import cycles and distribution of src/sael."""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "src" / "sael"
LEGACY_ALIAS = {"sael": "sael.cli.main", "serve": "sael.server.app", "sael_mcp": "sael.integration.mcp"}
WRAPPERS = ("sael.py", "serve.py", "sael_mcp.py")


def run(*args, stdin=None, cwd=ROOT):
    return subprocess.run([sys.executable, "-B", *args], cwd=cwd, input=stdin, capture_output=True,
                          text=True, encoding="utf8", timeout=180)


def module_name(path):
    parts = path.relative_to(PKG.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def import_graph():
    flat = {p.stem for p in ROOT.glob("*.py")}
    graph = {}
    for path in PKG.rglob("*.py"):
        graph[module_name(path)] = path
    nodes = {n: set() for n in graph}
    for name in flat - set(LEGACY_ALIAS):
        nodes[name] = set()
    for name, path in list(graph.items()):
        nodes[name] |= imports_of(path, name, flat, set(graph))
    for name in flat - set(LEGACY_ALIAS):
        nodes[name] |= imports_of(ROOT / (name + ".py"), name, flat, set(graph))
    return nodes


def import_time_nodes(tree):
    """Walk executable module/class bodies, excluding deferred function bodies."""
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def imports_of(path, name, flat, packaged):
    found = set()
    is_package = path.name == "__init__.py"
    for node in import_time_nodes(ast.parse(path.read_text(encoding="utf8"), filename=str(path))):
        targets = []
        if isinstance(node, ast.Import):
            targets = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = name.split(".") if is_package else name.split(".")[:-1]
                base = base[:len(base) - node.level + 1]
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            targets = [module] + [module + "." + a.name for a in node.names]
        for target in targets:
            target = LEGACY_ALIAS.get(target, target)
            if target in packaged:
                found.add(target)
            elif target.split(".")[0] in flat and target.split(".")[0] not in LEGACY_ALIAS:
                found.add(target.split(".")[0])
    found.discard(name)
    return found


def cyclic_components(graph):
    """Tarjan strongly connected components with more than one node."""
    index, low, stack, on, out, counter = {}, {}, [], set(), [], [0]

    def visit(start):
        work = [(start, iter(sorted(graph.get(start, ()))))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on.add(start)
        while work:
            node, children = work[-1]
            for child in children:
                if child not in graph:
                    continue
                if child not in index:
                    index[child] = low[child] = counter[0]
                    counter[0] += 1
                    stack.append(child)
                    on.add(child)
                    work.append((child, iter(sorted(graph[child]))))
                    break
                if child in on:
                    low[node] = min(low[node], index[child])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    comp = []
                    while True:
                        item = stack.pop()
                        on.discard(item)
                        comp.append(item)
                        if item == node:
                            break
                    if len(comp) > 1:
                        out.append(sorted(comp))

    for n in sorted(graph):
        if n not in index:
            visit(n)
    return out


class CycleCheckTest(unittest.TestCase):
    def test_detector_finds_a_cycle(self):
        found = cyclic_components({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}})
        self.assertEqual(found, [["a", "b", "c"]])
        self.assertEqual(cyclic_components({"a": {"b"}, "b": set()}), [])

    def test_deferred_imports_do_not_create_import_time_cycles(self):
        tree = ast.parse("import eager\ndef f():\n import deferred\nclass C:\n import class_time")
        imports = {node.names[0].name for node in import_time_nodes(tree) if isinstance(node, ast.Import)}
        self.assertEqual(imports, {"eager", "class_time"})

    def test_no_import_cycle_through_the_package(self):
        graph = import_graph()
        self.assertIn("sael.server.app", graph)
        self.assertTrue(graph["sael.server.app"], "app.py imports no modules; the parser is broken")
        bad = [c for c in cyclic_components(graph) if any(n.startswith("sael.") or n == "sael" for n in c)]
        self.assertEqual(bad, [])


class LegacyEntryPointTest(unittest.TestCase):
    def test_wrappers_are_thin_and_delegate(self):
        for name in WRAPPERS:
            text = (ROOT / ("tools/launchers/sael_mcp.py" if name == "sael_mcp.py" else name)).read_text(encoding="utf8")
            self.assertLess(len(text.splitlines()), 30, name)
            self.assertIn("src", text)
        for name in ("sael", "serve", "sael_mcp"):
            self.assertFalse((ROOT / ("tools/launchers/sael_mcp.py" if name == "sael_mcp" else name + ".py")).read_text(encoding="utf8").count("def ") > 0, name)

    def test_legacy_imports_resolve_to_package_modules(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "import serve; from tools.launchers import sael_mcp\n"
                "import sael\n"
                "assert serve.__name__ == 'sael.server.app', serve.__name__\n"
                "assert sael_mcp.__name__ == 'sael.integration.mcp', sael_mcp.__name__\n"
                "assert hasattr(sael, '__path__') and callable(sael.main) and callable(sael.parse)\n"
                "import sael.server.app as app; assert app is serve\n"
                "assert (serve.ROOT / 'viewer').is_dir() and (serve.ROOT / 'contracts' / 'schemas').is_dir()\n"
                "print('ok')\n" % str(ROOT))
        done = run("-c", code)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "ok"), done.stderr)

    def test_import_works_when_src_is_already_behind_the_root_on_sys_path(self):
        code = ("import sys; sys.path[:0] = [%r]; sys.path.append(%r)\n"
                "import serve; from tools.launchers import sael_mcp\n"
                "assert serve.__name__ == 'sael.server.app'\n"
                "import sael; assert hasattr(sael, '__path__')\n" % (str(ROOT), str(PKG.parent)))
        done = run("-c", code)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def test_monkeypatch_through_legacy_name_reaches_the_implementation(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "import serve, sael.server.app as app\n"
                "serve.PROJECT = 'patched'\n"
                "assert app.PROJECT == 'patched'\n" % str(ROOT))
        done = run("-c", code)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_cli_wrapper_matches_package_module(self):
        args = ["--format", "json", "eval-condition", "1 == 1"]
        legacy = run(str(ROOT / "sael.py"), *args)
        module = run("-c", "import sys; sys.path.insert(0, %r); sys.argv[0]='sael'; from sael.cli.main import main; "
                           "sys.exit(main(sys.argv[1:]))" % str(PKG.parent), *args)
        self.assertEqual(legacy.returncode, 0, legacy.stderr)
        self.assertEqual(json.loads(legacy.stdout)["status"], "value")
        self.assertEqual((legacy.returncode, legacy.stdout), (module.returncode, module.stdout), module.stderr)

    def test_cli_rejects_unknown_command(self):
        done = run(str(ROOT / "sael.py"), "no-such-command")
        self.assertEqual(done.returncode, 2)
        self.assertIn("invalid choice", done.stderr)

    def test_cli_bad_port_is_reported_not_crashed(self):
        done = run(str(ROOT / "sael.py"), "--project", str(ROOT / "examples" / "sync_fifo"), "serve",
                   "--port", "70000", "--no-open")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("invalid port", done.stderr)

    def test_serve_wrapper_help(self):
        done = run(str(ROOT / "serve.py"), "--help")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--port", done.stdout)

    def test_mcp_wrapper_initialize_and_parse_error(self):
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        done = run(str(ROOT / "tools/launchers/sael_mcp.py"), "--project", str(ROOT / "examples" / "sync_fifo"),
                   stdin=request + "\nnot json\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        replies = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(replies[0]["id"], 1)
        self.assertIn("protocolVersion", replies[0]["result"])
        self.assertEqual(replies[1]["error"]["code"], -32700)

    def test_mcp_wrapper_requires_project(self):
        done = run(str(ROOT / "tools/launchers/sael_mcp.py"))
        self.assertEqual(done.returncode, 2)


class DistributionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import setuptools.build_meta  # noqa: F401
            import wheel  # noqa: F401
        except ImportError as exc:
            raise unittest.SkipTest("setuptools/wheel not installed: %s" % exc)
        cls.out = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.out, True)
        leftovers = [p for p in (ROOT / "build", ROOT / "sael.egg-info") if not p.exists()]
        for p in leftovers:
            cls.addClassCleanup(shutil.rmtree, p, True)
        built = []
        for kind in ("build_wheel", "build_sdist"):
            code = ("import setuptools.build_meta as b, sys; print('ARTIFACT', b.%s(sys.argv[1]))" % kind)
            done = run("-c", code, str(cls.out))
            if done.returncode:
                raise AssertionError("build failed: " + done.stderr[-2000:])
            built.append(cls.out / [line[9:] for line in done.stdout.splitlines() if line.startswith("ARTIFACT ")][-1])
        cls.wheel, cls.sdist = built

    def test_wheel_contains_package_modules_and_entry_points(self):
        with zipfile.ZipFile(self.wheel) as z:
            names = set(z.namelist())
            entry = z.read([n for n in names if n.endswith("entry_points.txt")][0]).decode()
        for needed in ("sael/__init__.py", "sael/cli/main.py", "sael/server/app.py", "sael/integration/mcp.py",
                       "model_loader.py", "viewer/app/index.html", "contracts/schemas/project.schema.json",
                       "examples/sync_fifo/sael.project.yaml", "viewer/features/trace-graph/reverse-target.mjs",
                       "viewer/features/gap-review/trace-candidate-diff.mjs", "viewer/rendering/local-trace-directions.mjs"):
            self.assertIn(needed, names)
        for sub in ("cli", "server", "core", "project", "source", "parsers", "traceability", "analysis",
                    "combination", "verification", "review", "ai", "integration", "storage"):
            self.assertIn("sael/%s/__init__.py" % sub, names)
        for legacy in WRAPPERS:
            self.assertNotIn(legacy, names, "legacy launcher would shadow the sael package")
        for line in ("sael = sael.cli.main:main", "sael-serve = sael.cli.serve_launch:main",
                     "sael-mcp = sael.integration.mcp:main"):
            self.assertIn(line, entry)

    def test_every_root_module_is_shipped(self):
        listed = {p.stem for p in ROOT.glob("*.py")} - {"sael", "serve", "sael_mcp", "setup"}
        with zipfile.ZipFile(self.wheel) as z:
            shipped = {n[:-3] for n in z.namelist() if n.endswith(".py") and "/" not in n}
        self.assertEqual(sorted(listed - shipped), [])

    def test_sdist_contains_sources(self):
        import tarfile
        with tarfile.open(self.sdist) as t:
            names = {n.split("/", 1)[1] for n in t.getnames() if "/" in n}
        for needed in ("pyproject.toml", "src/sael/cli/main.py", "src/sael/server/app.py", "model_loader.py"):
            self.assertIn(needed, names)
            registered = {line.removeprefix("include ") for line in
                          (ROOT / "MANIFEST.in").read_text(encoding="utf8").splitlines()
                          if line.startswith("include ")}
            self.assertFalse(registered - names, "missing sdist resources: " + repr(sorted(registered - names)[:10]))


class MoveLedgerTest(unittest.TestCase):
    def test_every_recorded_move_matches_the_tree(self):
        ledger = json.loads((ROOT / "inventory" / "dir03-package-moves.json").read_text(encoding="utf8"))
        moved = {m["old_path"] for m in ledger["moves"]}
        self.assertEqual(len(moved), len(ledger["moves"]))
        discovered = {p.name for directory in (ROOT, ROOT / "compat/python") for p in directory.glob("*.py")
                      if p.read_text(encoding="utf8").startswith('"""Compatibility module.')}
        self.assertEqual(moved, set(WRAPPERS) | discovered)
        for move in ledger["moves"]:
            self.assertTrue((ROOT / move["new_path"]).is_file(), move["new_path"])
            self.assertTrue(move["new_path"].startswith("src/sael/" + move["subpackage"] + "/"))
            wrapper_path = move.get("wrapper_path", move["old_path"])
            if not (ROOT / wrapper_path).is_file() and (ROOT / "compat/python" / wrapper_path).is_file():
                wrapper_path = "compat/python/" + wrapper_path
            self.assertTrue((ROOT / wrapper_path).is_file(), wrapper_path)
            wrapper = (ROOT / wrapper_path).read_text(encoding="utf8")
            if move["old_path"] in WRAPPERS:
                self.assertIn("src", wrapper)
            else:
                self.assertIn(f"from sael.{move['subpackage']} import ", wrapper)
                self.assertIn("sys.modules[__name__]", wrapper)
            for extra in move.get("split", {}).values():
                self.assertTrue((ROOT / extra).is_file(), extra)


class PackageLayoutTest(unittest.TestCase):
    def test_runtime_resource_manifest_tracks_repository_assets(self):
        registered = {line.removeprefix("include ") for line in
                      (ROOT / "MANIFEST.in").read_text(encoding="utf8").splitlines()
                      if line.startswith("include ")}
        tracked = set(subprocess.check_output(
            ["git", "ls-files", "viewer", "contracts", "examples"], cwd=ROOT,
            text=True, encoding="utf8",
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_")}).splitlines())
        self.assertEqual(registered, tracked)

    def test_package_implementations_exist_at_new_paths(self):
        for new in ("cli/main.py", "server/app.py", "integration/mcp.py"):
            self.assertTrue((PKG / new).is_file(), new)


if __name__ == "__main__":
    unittest.main()
