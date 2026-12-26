"""Compatibility module. Implementation lives in sael.verification.formal_query_model."""
import sys
from sael.verification import formal_query_model as _implementation

sys.modules[__name__] = _implementation
