"""Compatibility entry point for sael.traceability.check_semantic_fixture."""
import sys
from sael.traceability import check_semantic_fixture as _implementation

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
