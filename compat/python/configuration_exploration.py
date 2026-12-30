"""Compatibility module. Implementation lives in sael.analysis.configuration_exploration."""
import sys
from sael.analysis import configuration_exploration as _implementation

sys.modules[__name__] = _implementation
