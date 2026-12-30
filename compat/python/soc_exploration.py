"""Compatibility module. Implementation lives in sael.analysis.soc_exploration."""
import sys
from sael.analysis import soc_exploration as _implementation

sys.modules[__name__] = _implementation
