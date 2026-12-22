import unittest

import model_loader
import providers

CAP = dict(providerId="P", modelId="m", structuredOutput=True, locality="remote",
           toolPolicy="none", cancelSupported=False)
REQ = dict(requestId="r1", taskId="t1", role="extract", templateVersion="v1", contextManifestRef="cm",
           allowedTargetKeys=["k1", "k2"], outputSchemaRef="os", maxOutputTokens=10, timeoutMs=1000,
           policyRef="pol")


class AdapterModelTest(unittest.TestCase):
    def test_capabilities(self):
        c = providers.AdapterCapabilities.from_dict(CAP)
        self.assertIsNone(c.modelVersion)
        self.assertIsNone(c.contextLimit)
        full = providers.AdapterCapabilities.from_dict({**CAP, "modelVersion": "1", "contextLimit": 5})
        self.assertEqual(full.contextLimit, 5)
        for bad in ({k: v for k, v in CAP.items() if k != "locality"}, {**CAP, "extra": 1},
                    {**CAP, "cancelSupported": "no"}, {**CAP, "contextLimit": 0}):
            with self.assertRaises(ValueError):
                providers.AdapterCapabilities.from_dict(bad)

    def test_request(self):
        r = providers.ModelRequest.from_dict(REQ)
        self.assertEqual(r.allowedTargetKeys, ("k1", "k2"))
        bad = [{k: v for k, v in REQ.items() if k != "policyRef"}, {**REQ, "timeoutMs": 0},
               {**REQ, "allowedTargetKeys": ["a", "a"]}, {**REQ, "role": ""}, {**REQ, "x": 1},
               {**REQ, "maxOutputTokens": "1"}]
        for b in bad:
            with self.assertRaises(ValueError):
                providers.ModelRequest.from_dict(b)

    def test_result_statuses(self):
        self.assertEqual(len(providers.MODEL_RESULT_STATUSES), 9)
        for s in providers.MODEL_RESULT_STATUSES:
            self.assertEqual(providers.ModelResult.from_dict(
                {"requestId": "r", "status": s, "diagnostics": []}).status, s)
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "ok", "diagnostics": []})

    def test_usage_null_and_defaults(self):
        r = providers.ModelResult.from_dict({"requestId": "r", "status": "timeout", "diagnostics": ["d"]})
        self.assertIsNone(r.usage)
        self.assertIn("usage", r.to_dict())
        self.assertIsNone(r.to_dict()["usage"])
        explicit = providers.ModelResult.from_dict(
            {"requestId": "r", "status": "success", "usage": None, "diagnostics": [], "parsedOutput": {"a": 1}})
        self.assertIsNone(explicit.usage)
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "success", "usage": 3, "diagnostics": []})
        with self.assertRaises(ValueError):
            providers.ModelResult.from_dict({"requestId": "r", "status": "success"})

    def test_unknown_type(self):
        with self.assertRaises(ValueError):
            model_loader.check_adapter_candidate("nope", {})


if __name__ == "__main__":
    unittest.main()
