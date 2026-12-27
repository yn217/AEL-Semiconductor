"""Fixed, read-only EXT-151 acceptance fixture using the existing catalog."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.core.template_ip_catalog import Catalog, compare_versions


def run_fixture():
    def release(version, depth_max, dependencies=()):
        return {
            "templateId": "sync_fifo", "version": version, "kind": "sync_fifo",
            "status": "approved",
            "parameters": [{"id": "DEPTH", "type": "integer", "domain": [1, depth_max]}],
            "ports": [{"name": "push", "direction": "in", "width": 1}],
            "assumptions": ["single_clock"], "dependencies": list(dependencies),
        }

    instance = {
        "kind": "sync_fifo", "values": {"DEPTH": 16},
        "ports": {"push": {"direction": "in", "width": 1}},
        "facts": {"single_clock": True},
    }
    catalog = Catalog([
        release("1.0", 8),
        release("2.0", 64),
        release("3.0", 64, [{"templateId": "gray", "version": "1.0"}]),
    ])
    return compare_versions(catalog, "sync_fifo", instance)


if __name__ == "__main__":
    print(json.dumps(run_fixture(), ensure_ascii=False, indent=2))
