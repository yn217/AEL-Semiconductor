"""Compatibility module. Implementation lives in sael.project.worktree_identity."""
import sys
from sael.project import worktree_identity as _implementation

sys.modules[__name__] = _implementation
