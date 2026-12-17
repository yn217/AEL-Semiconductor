"""Opt-in Core cold/warm project load with four million-line RTL files."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import serve
import source_index

FILE_COUNT = 4
LINES_PER_FILE = 1_000_000
BLOCK_LINES = 10_000
BLOCK = b"wire generated_signal;\r\n" * BLOCK_LINES


def run():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        project = shutil.copytree(serve.PROJECT, root / "project")
        cache = root / "cache"
        cache.mkdir()
        artifact_dir = project / ".sael/artifacts"
        template = json.loads((artifact_dir / "ART-RTL.json").read_text("utf8"))

        for n in range(FILE_COUNT):
            relative = f"rtl/bulk_{n}.sv"
            path = project / relative
            digest = hashlib.sha256()
            with path.open("wb") as stream:
                for _ in range(LINES_PER_FILE // BLOCK_LINES):
                    stream.write(BLOCK)
                    digest.update(BLOCK)
            record = deepcopy(template)
            record.update(id=f"ART-BULK-{n}", title=relative, path=relative,
                          contentHash=digest.hexdigest())
            (artifact_dir / f"ART-BULK-{n}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

        def measured_load(previous=None):
            phases = {}

            def wrap(name, owner, attribute):
                original = getattr(owner, attribute)

                def timed(*args, **kwargs):
                    started = perf_counter()
                    try:
                        return original(*args, **kwargs)
                    finally:
                        phases[name] = phases.get(name, 0.0) + (perf_counter() - started) * 1000
                return patch.object(owner, attribute, timed)

            with (wrap("collect_ms", model_loader.Model, "collect"),
                  wrap("read_object_ms", model_loader, "read_object"),
                  wrap("schema_check_ms", model_loader, "check_record"),
                  wrap("safe_path_ms", model_loader, "safe_path"),
                  wrap("source_index_ms", source_index, "index_files"),
                  wrap("checks_ms", model_loader.Model, "checks")):
                started = perf_counter()
                loaded = model_loader.load(project, previous=previous)
                elapsed = (perf_counter() - started) * 1000
            return loaded, elapsed, phases

        with patch.object(source_index, "cache_dir", return_value=cache):
            cold, cold_ms, cold_phases = measured_load()
            assert all(cold.sources[f"ART-BULK-{n}"].lines == LINES_PER_FILE + 1
                       for n in range(FILE_COUNT))

            warm, warm_ms, warm_phases = measured_load(previous=cold)
            assert cold.snapshot_id == warm.snapshot_id
            assert all(cold.sources[key].hash == warm.sources[key].hash for key in cold.sources)

        size = sum((project / f"rtl/bulk_{n}.sv").stat().st_size for n in range(FILE_COUNT))
        print(f"project_core_load files={FILE_COUNT} lines_per_file={LINES_PER_FILE:,} "
              f"rtl_bytes={size:,} cold_ms={cold_ms:.1f} warm_previous_snapshot_ms={warm_ms:.1f} "
              f"source_count={len(cold.sources)} same_snapshot=yes")
        for phase in ("collect_ms", "read_object_ms", "schema_check_ms", "safe_path_ms",
                      "source_index_ms", "checks_ms"):
            print(f"{phase} cold={cold_phases.get(phase, 0):.1f} warm={warm_phases.get(phase, 0):.1f}")


if __name__ == "__main__":
    run()
