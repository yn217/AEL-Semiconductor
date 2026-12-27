"""Compatibility module. Implementation lives in sael.core.combination_catalog."""
import sys
from sael.core import combination_catalog as _implementation

sys.modules[__name__] = _implementation
