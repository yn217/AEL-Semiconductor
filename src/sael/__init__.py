"""SAEL package root. Implementation moves here from the flat repository root incrementally (DIR-03)."""
from pathlib import Path
import sys

# Source checkouts retain the legacy imports used by existing integrations.
# Installed distributions expose these aliases as ordinary Python modules.
_compat = Path(__file__).resolve().parents[2] / "compat" / "python"
if _compat.is_dir() and str(_compat) not in sys.path:
    sys.path.append(str(_compat))


def __getattr__(name):
    # Legacy `import sael` resolved to the flat CLI module; keep its attributes reachable.
    if name.startswith("__"):
        raise AttributeError(name)
    from importlib import import_module
    return getattr(import_module("sael.cli.main"), name)
