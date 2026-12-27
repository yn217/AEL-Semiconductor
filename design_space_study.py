"""Compatibility module. Implementation lives in sael.analysis.design_space_study."""
import sys
from sael.analysis import design_space_study as _implementation

sys.modules[__name__] = _implementation
