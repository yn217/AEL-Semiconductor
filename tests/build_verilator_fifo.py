"""Build the FIFO Verilator output with a GCC-compatible C++ driver, without make."""
import argparse
from pathlib import Path
import subprocess
import sys


def command(obj, root, cxx, cxx_args, harness, coverage=False):
    include = root / 'include'
    generated = sorted(p for p in obj.glob('Vsync_fifo*.cpp') if not p.name.endswith('__ALL.cpp'))
    runtime = [include / name for name in ('verilated.cpp', 'verilated_dpi.cpp', 'verilated_threads.cpp')]
    if coverage:
        runtime.append(include / 'verilated_cov.cpp')
    if not (obj / 'Vsync_fifo.h').is_file() or not generated or not all(p.is_file() for p in [*runtime, harness]):
        raise ValueError('Incomplete Verilator output, runtime or FIFO harness')
    return [cxx, *cxx_args, '-std=c++17', '-O0', '-DVL_TIME_CONTEXT',
            f'-DVM_COVERAGE={int(coverage)}', '-DVM_TRACE=0', '-DVM_SC=0', '-DVM_TIMING=0',
            '-I' + str(obj), '-I' + str(include), '-I' + str(include / 'vltstd'),
            '-I' + str(harness.parent), *map(str, generated), *map(str, runtime), str(harness),
            '-o', str(obj / ('Vsync_fifo.exe' if sys.platform == 'win32' else 'Vsync_fifo'))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('obj', 'root', 'harness'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--cxx', required=True)
    parser.add_argument('--cxx-arg', action='append', default=[])
    parser.add_argument('--coverage', action='store_true')
    args = parser.parse_args()
    try:
        return subprocess.run(command(args.obj, args.root, args.cxx, args.cxx_arg,
                                      args.harness, args.coverage), check=False).returncode
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
