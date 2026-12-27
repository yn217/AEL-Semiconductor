"""Locate bundled runtime resources in a checkout or an installed wheel."""
from pathlib import Path

_package_file = Path(__file__).resolve()
_checkout = _package_file.parents[3]
RESOURCE_ROOT = (_checkout if (_checkout / "viewer" / "app" / "index.html").is_file()
                 else _package_file.parents[2])
