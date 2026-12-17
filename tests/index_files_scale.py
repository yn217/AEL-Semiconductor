"""Opt-in multi-file cold/warm source index benchmark; no project changes."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import PAGE, index_files

FILE_COUNT = 4
LINES_PER_FILE = 1_000_000
BLOCK_LINES = 10_000
BLOCK = b"wire generated_signal;\r\n" * BLOCK_LINES


def run():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        cache = root / "cache"
        cache.mkdir()
        paths = {}
        for n in range(FILE_COUNT):
            path = root / f"rtl_{n}.sv"
            with path.open("wb") as stream:
                for _ in range(LINES_PER_FILE // BLOCK_LINES):
                    stream.write(BLOCK)
            paths[f"ART-{n}"] = path

        size = sum(path.stat().st_size for path in paths.values())
        started = perf_counter()
        cold = index_files(paths, root, cache=cache, workers=4)
        cold_ms = (perf_counter() - started) * 1000
        assert all(source.lines == LINES_PER_FILE + 1 for source in cold.values())
        assert all(source.read(LINES_PER_FILE - PAGE + 1, PAGE)[-1] == "wire generated_signal;"
                   for source in cold.values())

        started = perf_counter()
        warm = index_files(paths, root, cache=cache, workers=4)
        warm_ms = (perf_counter() - started) * 1000
        assert {key: source.hash for key, source in cold.items()} == {
            key: source.hash for key, source in warm.items()}
        print(f"files={FILE_COUNT} lines_per_file={LINES_PER_FILE:,} total_bytes={size:,} "
              f"cold_index_ms={cold_ms:.1f} warm_sqlite_ms={warm_ms:.1f} "
              f"offset_bytes={sum(len(source.offsets)*source.offsets.itemsize for source in warm.values()):,}")


if __name__ == "__main__":
    run()
