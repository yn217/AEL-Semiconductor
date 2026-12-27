"""Compatibility module. Implementation lives in sael.analysis.operation_flow."""
import sys
from sael.analysis import operation_flow as _implementation

sys.modules[__name__] = _implementation
