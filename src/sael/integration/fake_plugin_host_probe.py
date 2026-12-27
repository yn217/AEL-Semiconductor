"""EXT-150-B fixed-fixture probe. No command or entry path is accepted."""
import hashlib
from pathlib import Path

from sael.integration import plugin_host
from sael.project.resources import RESOURCE_ROOT

FIXTURE = RESOURCE_ROOT / "tests" / "fixtures" / "fake_plugin"
# Git's LF representation. CRLF checkout is accepted and the actual bytes
# are still pinned separately for the host's execution-time check.
NORMALIZED_SHA256 = "6a3561614b6af2d025c4870c98996c0b19c09ac5feb57d2672dfee0cbc9ed25e"
MODES = frozenset(("ok", "crash", "partial_then_crash", "partial_exit0", "hang",
                   "huge", "bad_json", "wrong_id", "trailing_junk", "error_response"))


def fixture_digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def probe_fake_plugin(mode, *, timeout_s=None, max_response_bytes=None):
    """Run only the bundled, pinned fixture through the existing host."""
    if mode not in MODES:
        raise ValueError("Unknown fixture mode")
    entry = Path(FIXTURE) / "fake_plugin.py"
    data = entry.read_bytes()
    if fixture_digest(data) != NORMALIZED_SHA256:
        raise ValueError("Bundled fixture does not match the pinned version")
    manifest = {"manifestVersion": 1, "id": "ael.fixture.fake", "version": "1.0.0",
                "entry": entry.name, "digest": hashlib.sha256(data).hexdigest(),
                "capabilities": ["fake.echo"]}
    result = plugin_host.run_plugin(manifest, FIXTURE, "fake.echo", {"mode": mode},
                                    timeout_s=timeout_s, max_response_bytes=max_response_bytes)
    return {"fixtureVersion": manifest["version"], "fixtureRawDigest": manifest["digest"],
            "fixtureNormalizedDigest": NORMALIZED_SHA256, "hostResult": result}
