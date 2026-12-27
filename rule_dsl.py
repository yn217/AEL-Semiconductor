"""Compatibility module. Implementation lives in sael.core.rule_dsl."""
import sys
from sael.core import rule_dsl as _implementation

sys.modules[__name__] = _implementation
