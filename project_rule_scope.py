"""Compatibility module. Implementation lives in sael.project.project_rule_scope."""
import sys
from sael.project import project_rule_scope as _implementation

sys.modules[__name__] = _implementation
