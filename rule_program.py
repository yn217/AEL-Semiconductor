"""Compatibility module. Implementation lives in sael.core.rule_program."""
import sys
from sael.core import rule_program as _implementation

sys.modules[__name__] = _implementation
