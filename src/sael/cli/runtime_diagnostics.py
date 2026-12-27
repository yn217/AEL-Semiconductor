"""Local runtime diagnostics for the CLI and Workbench launcher."""
from importlib import import_module, metadata, util
import platform
import sys


DEPENDENCIES = (
    ("jsonschema", "jsonschema"),
    ("PyYAML", "yaml"),
    ("pyslang", "pyslang.syntax"),
    ("pypdf", "pypdf"),
    ("z3-solver", "z3"),
)


def diagnose(*, check_imports=True):
    """Report installed versions and, when requested, verify module imports."""
    dependencies = []
    for distribution, module in DEPENDENCIES:
        version = None
        try:
            version = metadata.version(distribution)
            if check_imports:
                import_module(module)
            elif util.find_spec(module.split(".")[0]) is None:
                raise ModuleNotFoundError(module)
            state, detail = ("imported" if check_imports else "installed"), None
        except (metadata.PackageNotFoundError, ImportError, OSError, ValueError) as exc:
            state, detail = "unavailable", type(exc).__name__
        dependencies.append(dict(distribution=distribution, module=module, version=version,
                                 state=state, detail=detail))
    return dict(python=platform.python_version(), executable=sys.executable,
                platform=platform.platform(), dependencies=dependencies,
                available=all(d["state"] != "unavailable" for d in dependencies))
