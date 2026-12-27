"""Compatibility module. Implementation lives in sael.core.usability_eval."""
import sys
from sael.core import usability_eval as _implementation

sys.modules[__name__] = _implementation
