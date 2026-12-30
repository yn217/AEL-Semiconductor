"""Compatibility module. Implementation lives in sael.core.product_release_workflow."""
import sys
from sael.core import product_release_workflow as _implementation

sys.modules[__name__] = _implementation
