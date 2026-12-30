"""Compatibility module. Implementation lives in sael.review.candidate_conflict."""
import sys
from sael.review import candidate_conflict as _implementation

sys.modules[__name__] = _implementation
