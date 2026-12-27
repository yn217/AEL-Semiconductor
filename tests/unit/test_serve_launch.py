from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.cli import main as sael
import serve


class ServeLaunchTests(unittest.TestCase):
    def test_direct_entry_forwards_options_without_opening_browser(self):
        with patch.object(sael, 'main', return_value=0) as cli:
            self.assertEqual(serve.main(['--project', 'other', '--profile', 'fast', '--port', '9001']), 0)
            cli.assert_called_once_with(['--project', 'other', '--profile', 'fast', 'serve', '--no-open', '--port', '9001'])
        with patch.object(sael, 'main', return_value=0) as cli:
            serve.main([])
            cli.assert_called_once_with(['--project', str(serve.PROJECT), 'serve', '--no-open'])

    def test_cli_opens_by_default_and_can_disable(self):
        project = Path("fixture")
        with patch.object(sael, "project_dir", return_value=project), patch.object(serve, "run") as run:
            sael.execute(sael.parse(["serve"]))
            self.assertTrue(run.call_args.kwargs["open_browser"])
            sael.execute(sael.parse(["serve", "--no-open"]))
            self.assertFalse(run.call_args.kwargs["open_browser"])

    def test_launch_only_after_binding_and_using_actual_port(self):
        server = MagicMock()
        server.server_port = 12345
        context = MagicMock()
        context.__enter__.return_value = server
        with patch.object(serve, "WorkbenchHTTPServer", return_value=context), \
             patch.object(serve, "State") as state, patch.object(serve.threading, "Thread") as thread:
            state.return_value.index_state = "idle"
            serve.run(Path("fixture"), port=0, open_browser=True)
            thread.assert_called_once_with(target=serve.open_workbench_browser,
                                           args=("http://127.0.0.1:12345/",), daemon=True)
            thread.return_value.start.assert_called_once()
            server.serve_forever.assert_called_once()

    def test_browser_failure_is_nonfatal(self):
        with patch("webbrowser.open", return_value=False), patch("sys.stderr") as stderr:
            serve.open_workbench_browser("http://127.0.0.1:12345/")
            self.assertTrue(stderr.write.called)
