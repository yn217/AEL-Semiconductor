"""Compatibility module. Implementation lives in sael.analysis.analysis_artifact. """
import sys
from sael.analysis import analysis_artifact as _implementation

sys.modules[__name__] = _implementation
