"""Compatibility module. Implementation lives in sael.analysis.signal_dataflow."""
import sys
from sael.analysis import signal_dataflow as _implementation

sys.modules[__name__] = _implementation
