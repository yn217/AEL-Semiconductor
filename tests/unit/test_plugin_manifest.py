"""EXT-150: minimal manifest check and capability registry on a bundled fake plugin descriptor. Candidate contract."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import plugin_manifest as p

FAKE = {
    "manifestVersion": 1, "id": "ael.analyzer.cdc", "name": "CDC Analyzer", "version": "1.0.0", "sdkVersion": "1.0",
    "aelCompatibility": ">=0.83.0",
    "runtime": {"type": "process", "protocol": "json-rpc-2.0", "entry": "cdc_analyzer"},
    "capabilities": ["rtl.analyze", "cdc.detect", "diagnostic.publish"],
    "permissions": ["rtl.read", "specification.read", "graph.read", "artifact.write"],
    "execution": {"incremental": True, "parallel": True, "deterministic": True, "cancellable": True, "timeoutMs": 120000},
}
HOST = "0.83.0"


def mut(**kw):
    m = copy.deepcopy(FAKE)
    m.update(kw)
    return m


def codes(r):
    return [e["code"] for e in r["errors"]] + [e["code"] for e in r["unsupported"]]


class Manifest(unittest.TestCase):
    def test_normal_ready_and_nothing_granted(self):
        r = p.check_manifest(FAKE, HOST)
        self.assertEqual(r["status"], "Ready")
        self.assertEqual(r["grantedPermissions"], [])
        self.assertEqual(r["requestedPermissions"], FAKE["permissions"])

    def test_invalid(self):
        for kw, code in [
            (dict(id="CDC"), "ID_INVALID"), (dict(version="1.0"), "VERSION_NOT_SEMVER"),
            (dict(aelCompatibility="^0.83"), "COMPATIBILITY_RANGE_INVALID"),
            (dict(runtime={"type": "process", "protocol": "json-rpc-2.0"}), "RUNTIME_INVALID"),
            (dict(capabilities=[]), "FIELD_INVALID"),
            (dict(capabilities=["rtl.analyze", "rtl.analyze"]), "DUPLICATE_ENTRY"),
            (dict(permissions=["network"]), "PERMISSION_DENIED_BY_DEFAULT"),
            (dict(permissions=["project.write"]), "PERMISSION_DENIED_BY_DEFAULT"),
            (dict(execution={"incremental": True}), "EXECUTION_INVALID"),
            (dict(capabilities=["Bad Cap"]), "CAPABILITY_NAME_INVALID"),
            (dict(manifestVersion="1"), "FIELD_INVALID"),
        ]:
            r = p.check_manifest(mut(**kw), HOST)
            self.assertEqual(r["status"], "Invalid", kw)
            self.assertIn(code, codes(r), kw)
        self.assertEqual(p.check_manifest(None, HOST)["status"], "Invalid")
        m = mut()
        del m["id"]
        self.assertEqual(p.check_manifest(m, HOST)["status"], "Invalid")

    def test_unsupported_is_not_accepted(self):
        r = p.check_manifest(mut(capabilities=["rtl.analyze", "timing.sta"]), HOST)
        self.assertEqual(r["status"], "Invalid")
        self.assertEqual(r["unsupported"][0]["code"], "CAPABILITY_UNKNOWN")
        r = p.check_manifest(mut(permissions=["rtl.read", "gpu.use"]), HOST)
        self.assertEqual(r["unsupported"][0]["code"], "PERMISSION_UNKNOWN")

    def test_incompatible(self):
        r = p.check_manifest(FAKE, "0.82.9")
        self.assertEqual((r["status"], r["errors"][0]["code"]), ("Incompatible", "HOST_TOO_OLD"))
        self.assertEqual(p.check_manifest(mut(sdkVersion="2.0"), HOST)["status"], "Incompatible")
        self.assertEqual(p.check_manifest(mut(manifestVersion=2), HOST)["status"], "Incompatible")
        m = copy.deepcopy(FAKE)
        m["runtime"]["protocol"] = "grpc"
        self.assertEqual(p.check_manifest(m, HOST)["status"], "Incompatible")

    def test_host_version_must_be_valid_and_prerelease_is_below_release(self):
        for host in (None, "", "0.83.0\n", "0.83.0-rc.1"):
            with self.subTest(host=host):
                self.assertEqual(p.check_manifest(FAKE, host)["status"], "Incompatible")
        self.assertEqual(p.check_manifest(FAKE, "0.83.0+build")["status"], "Ready")
        self.assertEqual(p.check_manifest(FAKE, "0.84.0-rc.1")["status"], "Ready")
        self.assertEqual(p.check_manifest(mut(id="ael.plugin\n"), HOST)["status"], "Invalid")

    def test_registry(self):
        reg = p.Registry(HOST)
        self.assertEqual(reg.register(FAKE)["status"], "Ready")
        self.assertEqual(reg.register(FAKE)["errors"][0]["code"], "DUPLICATE_ID_VERSION")
        self.assertEqual(reg.register(mut(id="ael.other"))["status"], "Ready")
        self.assertEqual(reg.register(mut(id="BAD"))["status"], "Invalid")
        self.assertEqual(reg.providers("cdc.detect"), ["ael.analyzer.cdc@1.0.0", "ael.other@1.0.0"])
        self.assertEqual(reg.providers("nothing.here"), [])
        self.assertEqual(len(reg.rejected), 2)
        self.assertEqual(len(reg.plugins()), 2)

    def test_registry_results_cannot_mutate_registered_capabilities(self):
        reg = p.Registry(HOST)
        result = reg.register(FAKE)
        result["capabilities"].append("network")
        reg.plugins()[0]["capabilities"].append("network")
        self.assertEqual(reg.providers("network"), [])
        self.assertEqual(reg.providers("cdc.detect"), ["ael.analyzer.cdc@1.0.0"])

    def test_unknown_fields_and_invalid_semver_are_not_ready(self):
        for manifest in (mut(extra=True), mut(runtime=dict(FAKE["runtime"], shell=True)),
                         mut(execution=dict(FAKE["execution"], network=True)),
                         mut(version="1.0.0-01"), mut(version="1.0.0-alpha..1")):
            with self.subTest(manifest=manifest):
                self.assertEqual(p.check_manifest(manifest, HOST)["status"], "Invalid")
        first = p.check_manifest(FAKE, HOST)
        second = p.check_manifest(mut(name="Changed"), HOST)
        self.assertNotEqual(first["manifestDigest"], second["manifestDigest"])
        self.assertFalse(first["executionAuthorized"])


if __name__ == "__main__":
    unittest.main()
