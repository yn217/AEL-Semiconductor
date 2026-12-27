"""Compatibility module. Implementation lives in sael.source.source_evidence_store."""
import sys
from sael.source import source_evidence_store as _implementation

sys.modules[__name__] = _implementation
