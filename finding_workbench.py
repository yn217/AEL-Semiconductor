"""Compatibility module. Implementation lives in sael.review.finding_workbench. """
import sys
from sael.review import finding_workbench as _implementation

sys.modules[__name__] = _implementation
