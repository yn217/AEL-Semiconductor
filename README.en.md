# AEL-Semiconductor

[日本語](README.md) | English

Python implementations live in `src/sael/`. Historical import aliases live
in [compat/python](compat/README.md); root launchers remain available.
The root `setup.py` handles distribution resources. Add implementations under
`src/sael/` and legacy aliases under `compat/python/`. Package build outputs
such as `build/`, `dist/` and `*.egg-info/` are ignored.

### Python file layout

| Location | Purpose |
| --- | --- |
| `sael.py` | Legacy CLI launcher for `src/sael/cli/main.py` |
| `serve.py` | Legacy viewer launcher for `src/sael/server/` and `src/sael/cli/` |
| `tools/launchers/sael_mcp.py` | Legacy MCP launcher for `src/sael/integration/mcp.py` |
| `setup.py` | Distribution hook using `src/sael/build_resources.py` |
| `compat/python/` | Historical import aliases |
| `src/sael/`, `tools/`, `tests/` | Product code, development tools, and tests |

Installed entry points are `sael`, `sael-serve`, and `sael-mcp`.

A local-first traceability workbench for semiconductor design and verification. Connect design intent and specifications to SystemVerilog RTL, UVM test patterns, SVA properties, and verification evidence.

The primary workflow is a browser-based comparison view. Navigate from a requirement to its source, inspect corresponding RTL and verification artifacts, and review proposed links with their evidence. The local Core serves the Web UI; a dedicated desktop application is not required.

## Workbench screenshots

These views use the synchronous FIFO demo fixture. Candidate links and executed verification evidence are presented separately.

### Specification and RTL comparison

![Specification and RTL comparison](evidence/browser/mvp-review/dark-spec-rtl.png)

[Light theme](evidence/browser/mvp-review/light-spec-rtl.png) · [Multiple linked ranges](evidence/browser/mvp-review/dark-multiple-links.png)

### Specification and verification patterns

![Specification and verification pattern comparison](evidence/browser/mvp-review/dark-spec-pattern.png)

[Light theme](evidence/browser/mvp-review/light-spec-pattern.png) · [SVA comparison](evidence/browser/mvp-review/dark-spec-sva.png) · [Verification matrix](evidence/browser/mvp-review/dark-matrix.png)

### Three-pane comparison

![Specification, RTL and verification pattern in three panes](evidence/browser/three-pane/three-pane-1920-dark.png)

[Light theme](evidence/browser/three-pane/three-pane-1920-light.png) · [Pinned RTL comparison](evidence/browser/workspace-pinned/pinned-comparison-light.png) · [Specification review](docs/screenshots/spec-review/spec-review-light.png)

The [UI redesign mockups](docs/mockups/workbench-ui/README.md) are design concepts. The [browser capture manifest](evidence/browser/mvp-review/capture.json) records the corresponding demo screenshots and hashes.

## Quick start

Use Python 3.10 or newer. From the repository root, install dependencies and start the local server.

```powershell
python -m pip install -r requirements.txt
python serve.py
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) in Chrome or Edge. Stop the server with Ctrl+C. To select a project, profile, or port, use:

```powershell
python serve.py --port 9000 --project <project-root> --profile <profile-id>
python serve.py --help
```

For the [synchronous FIFO demo](examples/sync_fifo/), select REQ-FIFO-003-A and enable candidate following. Inspect the `wr_accept` assignment and the pattern's stimulus and expected values. Open the source or SVA link to jump to the original text. Pin the RTL pane and select another requirement to keep the comparison target fixed. Select an RTL expression to preview a manual link; saving requires a reason and confirmation.

Original specifications and RTL remain read-only. Proposals and reviews are recorded under the project's `.sael` directory. The demo data includes unapproved drafts. Starting the viewer does not run a simulator.

## Project and integration

To allow switching between registered projects:

```powershell
python sael.py --project C:\work\project-a serve --no-open --project-to-open C:\work\project-b
```

Select a registered project from File → Project. Each project uses a separate loopback port and session. External model transmission is disabled for additional projects. The child servers stop when the parent process exits.

AI-assisted extraction, link candidates, independent review, and change-impact review are optional. Configure a model using `provider-config.example.json` and keep API keys in environment variables. External transmission requires explicit CLI and task-level permission. AI suggestions remain subject to human review; they do not constitute verification runs or approvals. See the [AI harness specification](specifications/ai-harness/14-ai-harness.md).

## Documentation

Most detailed specifications are currently in Japanese.

| Topic | Reference |
| --- | --- |
| Feature index | [Specifications by function](docs/specification-by-function.md) |
| Product and traceability | [Product requirements](specifications/product/01-product-requirements.md) · [Trace model](specifications/traceability/02-trace-model.md) |
| Workbench | [UI specification](specifications/workbench/03-workbench.md) · [Interaction details](specifications/workbench/07-workbench-interaction-detail.md) |
| Architecture | [Implementation architecture](specifications/architecture/04-architecture.md) · [Runtime and large-data handling](specifications/workbench/34-workbench-runtime.md) |
| Verification | [MVP readiness](specifications/acceptance/37-mvp-readiness.md) · [FIFO simulation with Verilator](specifications/verification/36-fifo-simulation.md) |
| Contracts | [Schema contract](specifications/data-model/19-schema-contract.md) · [API, index and CLI](specifications/integration/20-api-index-cli-contract.md) |
| Interoperability | [AEL compatibility investigation](specifications/integration/ael-interoperability.md) |

The [Japanese README](README.md) also contains the historical specification and implementation index. Consult the linked acceptance documents for current limitations and outstanding work.
