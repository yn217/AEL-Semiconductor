"""Local diagnostic export preview. No network or filesystem operations."""
import json
import re

from .security_confidentiality import REDACTED, redact

_PRIVATE_KEYS = frozenset({"authorization", "proxyauthorization", "cookie", "setcookie", "apikey", "accesstoken",
                           "refreshtoken", "session", "sessiontoken", "password", "secret", "credentials", "token",
                           "source", "sourcebody", "prompt", "input", "body"})
_AUTH = re.compile(r"(?i)(\b(?:authorization|proxy-authorization)\s*[:=]\s*)(?:basic|bearer)\s+[^\s,;]+")
_TOKEN = re.compile(r"(?i)(\btoken\s*[:=]\s*)[^\s,;&\"'}]+")


def diagnostic_preview(entries, secrets=()):
    """Redact structured fields and text before displaying a user-reviewed export."""
    if not isinstance(entries, (list, tuple)):
        raise ValueError("diagnostic entries must be a list")
    secrets = tuple(s for s in secrets if isinstance(s, str) and s)

    def clean(value, depth=0):
        if depth > 16:
            return REDACTED
        if isinstance(value, dict):
            return {str(k): REDACTED if re.sub(r"[^a-z0-9]", "", str(k).lower()) in _PRIVATE_KEYS
                    else clean(v, depth + 1) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v, depth + 1) for v in value]
        if isinstance(value, str):
            value = _AUTH.sub(lambda m: m.group(1) + REDACTED, redact(value, secrets))
            return _TOKEN.sub(lambda m: m.group(1) + REDACTED, value)
        if value is None or type(value) in (int, float, bool):
            return value
        return REDACTED

    lines, changed = [], 0
    for entry in entries:
        safe = clean(entry)
        changed += safe != entry
        lines.append(safe if isinstance(safe, str) else json.dumps(safe, ensure_ascii=False, sort_keys=True))
    return dict(lines=lines, lineCount=len(lines), redactedLineCount=changed,
                written=False, requiresConfirmation=True)
