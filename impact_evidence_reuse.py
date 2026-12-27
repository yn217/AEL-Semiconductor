"""Compatibility module. Implementation lives in sael.analysis.impact_evidence_reuse."""
import sys
from sael.analysis import impact_evidence_reuse as _implementation

sys.modules[__name__] = _implementation
