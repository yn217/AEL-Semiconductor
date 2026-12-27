"""Compatibility module. Implementation lives in sael.analysis.mutation_workbench."""
import sys
from sael.analysis import mutation_workbench as _implementation

sys.modules[__name__] = _implementation
