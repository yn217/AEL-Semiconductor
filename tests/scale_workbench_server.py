"""Serve the generated bundle-scale fixture read-only for in-app browser measurements."""
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import serve
import source_index


class ScaleState(serve.State):
    def refresh(self, *, cancel_event=None, progress=None):
        with self.lock:
            previous = self.versions[0] if self.versions else None
            model = model_loader.load(self.project, self.profile, previous=previous,
                allow_bundles=True, cancel_event=cancel_event, progress=progress)
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            if progress:
                progress("browse", 0, None)
            return self.publish(model, cancel_event=cancel_event)


class ReadOnlyHandler(serve.Handler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        if self.path == "/api/v1/index/cancel":
            return super().do_POST()
        self.error(403, "Scale measurement server is read-only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--port", type=int, default=8794)
    args = parser.parse_args()
    project = args.project.resolve()
    config = model_loader.read_object(project / "sael.project.yaml")
    if config.get("projectId") != "SCALE-BENCH":
        parser.error("Expected a generated SCALE-BENCH project")
    with ThreadingHTTPServer(("127.0.0.1", args.port), ReadOnlyHandler) as server:
        server.project, server.profile = project, None
        server.state = ScaleState(server)
        print(f"http://127.0.0.1:{server.server_port}/?metrics=1", flush=True)
        server.state.poll()
        server.serve_forever()


if __name__ == "__main__":
    main()
