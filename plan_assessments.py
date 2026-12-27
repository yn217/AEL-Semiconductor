"""Compatibility module. Implementation lives in sael.core.plan_assessments."""
import sys
from sael.core import plan_assessments as _implementation

sys.modules[__name__] = _implementation
