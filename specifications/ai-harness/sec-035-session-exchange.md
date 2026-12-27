# SEC-035 local session exchange

The execution workbench supports local manual package export for an active lease.
Select the task and read its ledger, then choose the exchange operation. The package
is written to `.sael/exchange/<packageDigest>.json`. Place a JSONL response in the
matching `<packageDigest>.result.jsonl` file and use exchange preview before submission.
The existing structured validator and fenced ledger handle submission. A changed
package or expired lease cannot be committed through this path.

No provider is launched and no external transfer is performed. Review the applicable
send policy before transferring a package outside the project. Provider capability
profiles remain UNKNOWN until verified locally. CLI execution, OS sandbox verification,
provider quota handling and automated session resumption remain unimplemented.

Official documentation references are recorded in the capability profiles. They do
not establish local login status or authorize execution.
