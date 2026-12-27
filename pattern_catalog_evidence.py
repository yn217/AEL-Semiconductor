"""Compatibility module. Implementation lives in sael.verification.pattern_catalog_evidence."""
import sys
from sael.verification import pattern_catalog_evidence as _implementation

sys.modules[__name__] = _implementation
