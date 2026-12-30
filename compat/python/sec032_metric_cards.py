"""Compatibility module. Implementation lives in sael.core.sec032_metric_cards."""
import sys
from sael.core import sec032_metric_cards as _implementation

sys.modules[__name__] = _implementation
