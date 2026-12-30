"""Compatibility module. Implementation lives in sael.analysis.incremental_rtl."""
import sys
from sael.analysis import incremental_rtl as _implementation

sys.modules[__name__] = _implementation
