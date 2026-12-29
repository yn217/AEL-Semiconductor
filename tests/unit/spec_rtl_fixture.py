"""Explicit synthetic scope and mappings for candidate comparison tests only."""
from hashlib import sha256
from pathlib import Path
import re

from sael.analysis.spec_rtl_comparison import compare_acceptance, comparison_scope_digest


def compare_fixture(acceptance, rtl, mapping=None, signal_widths=None):
    spec = Path(__file__).resolve().parents[2] / 'examples/sync_fifo/specs/fifo.md'
    module = re.search(r'\bmodule\s+(\w+)', rtl)
    scope = dict(specDigest=sha256(spec.read_text(encoding='utf8').encode()).hexdigest(),
                 rtlDigest=sha256(rtl.encode()).hexdigest(), module=module[1] if module else 'missing',
                 profile='synthetic-fixed-fifo')
    if mapping is not None and not isinstance(mapping, dict):
        return compare_acceptance(acceptance, rtl, mapping, signal_widths, scope=scope)
    digest = comparison_scope_digest(scope)
    entries = {name: dict(rtl=name, approved=True) for name in (signal_widths or {})}
    for name, entry in (mapping or {}).items():
        if isinstance(entry, dict) and entry.get('rtl') != name:
            entries.pop(entry.get('rtl'), None)
    entries.update(mapping or {})
    entries = {name: dict(value, scopeDigest=digest, sourceRefs=['fixture:explicit-map'])
               if isinstance(value, dict) else value for name, value in entries.items()}
    return compare_acceptance(acceptance, rtl, entries, signal_widths, scope=scope)
