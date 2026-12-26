"""Compatibility module. Implementation lives in sael.analysis.analysis_pass. """
import sys
from sael.analysis import analysis_pass as _implementation

sys.modules[__name__] = _implementation
