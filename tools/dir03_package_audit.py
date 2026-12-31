"""Check DIR-03 move records against package files and distribution configuration."""
import json
from pathlib import Path
import re
import sys

if __package__:
    from .dir_paths import unique_moves, safe_path
else:
    from dir_paths import unique_moves, safe_path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHERS = {"sael.py", "serve.py", "sael_mcp.py"}


def _array(config, key):
    match = re.search(r"(?ms)^" + re.escape(key) + r"\s*=\s*\[(.*?)\]", config)
    return set(re.findall(r'"([^"]+)"', match.group(1))) if match else set()


def check(root=ROOT):
    root = Path(root)
    ledger = json.loads((root / "inventory/dir03-package-moves.json").read_text(encoding="utf8"))
    moves = ledger["moves"]
    try:
        unique_moves((row["old_path"], row["new_path"], "DIR-03") for row in moves)
    except (ValueError, KeyError, TypeError) as exc:
        return ["invalid package moves: " + str(exc)]
    config = (root / "pyproject.toml").read_text(encoding="utf8")
    packages, modules = _array(config, "packages"), _array(config, "py-modules")
    errors = []
    for row in moves:
        old, new = row["old_path"], row["new_path"]
        package = row.get("subpackage")
        if (not isinstance(package, str) or not new.startswith("src/sael/" + package + "/")
                or "sael." + package not in packages):
            errors.append("package not distributed: " + new)
        if row.get("old_path_now") != "compat-wrapper":
            errors.append("unknown compatibility state: " + old)
        wrapper = row.get("wrapper_path", old)
        if not (root / wrapper).is_file() and (root / "compat/python" / old).is_file():
            wrapper = "compat/python/" + old
        for path in (wrapper, new, *row.get("split", {}).values()):
            if not safe_path(path) or not (root / path).is_file():
                errors.append("missing or unsafe package path: " + str(path))
        if old not in LAUNCHERS and Path(old).stem not in modules:
            errors.append("legacy module not distributed: " + old)
        if not (root / "src/sael" / str(package) / "__init__.py").is_file():
            errors.append("missing package initializer: " + str(package))
    return errors


if __name__ == "__main__":
    errors = check()
    print("\n".join(errors) if errors else "DIR-03 package mappings verified.")
    sys.exit(bool(errors))
