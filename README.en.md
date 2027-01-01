# AEL-Semiconductor

[日本語](README.md) | English

A local web tool for comparing semiconductor specifications, RTL (hardware source code), and verification patterns side by side.

For example, select a requirement that a FIFO must reject reads when empty. Inspect the corresponding SystemVerilog condition and verification pattern in their original sources. Follow links and review candidates to investigate mismatches and verification gaps.

## What you can do

- Compare specifications, RTL, verification patterns, and SVA assertions.
- Navigate from requirements to code and back.
- Review proposed links against their evidence and distinguish them from approved links.

Source files remain read-only. A proposed link does not mean a test passed, and starting the viewer does not run a simulator.

## Quick start

Install Python 3.10 or newer and use Chrome or Edge. From the repository root, run

```powershell
python -m pip install -r requirements.txt
python serve.py
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) in your browser. Press Ctrl+C in the terminal to stop the server. Installing dependencies initially requires network access.

In the synchronous FIFO demo, select REQ-FIFO-003-A and enable candidate following to inspect the RTL and verification pattern. Pin the RTL pane to keep its comparison target while selecting another requirement.

Use `python serve.py --project <project-root> --profile <profile-id>` for another project, or `python serve.py --port 9000` to change the port. See `python serve.py --help` and the [operations guide](docs/32-installation-and-operations.md) for details.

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

## For developers

Python code lives in `src/sael/`, compatibility modules in `compat/python/`, development tools in `tools/`, and tests in `tests/`. See the [architecture](specifications/architecture/04-architecture.md) and [specification index](specifications/INDEX.md).
