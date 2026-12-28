"""Local candidate runner for sparse memory sequences (no RTL-derived expectations)."""
import argparse
import json
import sys
from pathlib import Path

from .memory_contract import evaluate_memory_sequence


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--profile', required=True)
    parser.add_argument('--touched-only', action='store_true', help='emit only accessed or sampled addresses per cycle')
    args = parser.parse_args(argv)
    try:
        if args.input.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('input exceeds 8 MiB')
        data = json.loads(args.input.read_text(encoding='utf-8'), object_pairs_hook=_unique_pairs)
        if (data.get('snapshot'), data.get('profile')) != (args.snapshot, args.profile):
            raise ValueError('scope mismatch')
        initial = {}
        for key, value in data['initial'].items():
            if not key.isascii() or not key.isdecimal() or str(int(key)) != key:
                raise ValueError('noncanonical address')
            initial[int(key)] = value
        for row in evaluate_memory_sequence(data['memory'], initial, data['cycles'],
                                            snapshot=args.snapshot, profile=args.profile, touched_only=args.touched_only):
            print(json.dumps(row, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
