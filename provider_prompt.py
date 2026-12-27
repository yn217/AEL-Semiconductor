"""Compatibility module. Implementation lives in sael.integration.provider_prompt."""
import sys
from sael.integration import provider_prompt as _implementation

sys.modules[__name__] = _implementation
