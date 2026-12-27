"""The scale server follows the same refresh contract as the workbench."""
import sys
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scale_workbench_server as scale


class ScaleRefreshTests(unittest.TestCase):
    def test_only_benchmark_frame_allows_same_origin_embedding(self):
        handler = object.__new__(scale.ReadOnlyHandler)
        policy = "default-src 'self'; frame-ancestors 'none'"
        with patch.object(scale.serve.Handler, "send_header") as send:
            handler.path = "/?metrics=1"
            handler.send_header("Content-Security-Policy", policy)
            send.assert_called_with("Content-Security-Policy", "default-src 'self'; frame-ancestors 'self'")
            handler.path = "/"
            handler.send_header("Content-Security-Policy", policy)
            send.assert_called_with("Content-Security-Policy", policy)

    def test_refresh_forwards_verification_and_previous_snapshot(self):
        state = MagicMock()
        state.versions = [object()]
        model = object()
        state.publish.return_value = model
        with patch.object(scale.model_loader, "load", return_value=model) as load:
            self.assertIs(scale.ScaleState.refresh(state, verify=True), model)
        load.assert_called_once_with(state.project, state.profile, previous=state.versions[0],
                                     allow_bundles=True, cancel_event=None, progress=None, verify=True)
        state.publish.assert_called_once_with(model, cancel_event=None)


if __name__ == "__main__":
    unittest.main()
