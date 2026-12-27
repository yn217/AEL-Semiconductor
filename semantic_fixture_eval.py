"""Compatibility module. Implementation lives in sael.analysis.semantic_fixture_eval."""
import sys
from sael.analysis import semantic_fixture_eval as _implementation

sys.modules[__name__] = _implementation
