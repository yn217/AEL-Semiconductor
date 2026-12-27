"""Compatibility module. Implementation lives in sael.analysis.design_rule_check."""
import sys
from sael.analysis import design_rule_check as _implementation

sys.modules[__name__] = _implementation
