"""Compatibility module. Implementation lives in sael.analysis.change_impact_review_model."""
import sys
from sael.analysis import change_impact_review_model as _implementation

sys.modules[__name__] = _implementation
