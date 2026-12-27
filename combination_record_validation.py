"""Compatibility module. Implementation lives in sael.traceability.combination_record_validation."""
import sys
from sael.traceability import combination_record_validation as _implementation

sys.modules[__name__] = _implementation
