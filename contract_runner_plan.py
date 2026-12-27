"""Compatibility module. Implementation lives in sael.analysis.contract_runner_plan."""
import sys
from sael.analysis import contract_runner_plan as _implementation

sys.modules[__name__] = _implementation
