"""Compatibility module. Implementation lives in sael.source.source_evidence_links."""
import sys
from sael.source import source_evidence_links as _implementation

sys.modules[__name__] = _implementation
