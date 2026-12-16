# v0.83 Plugin SDK — EXT-150

状態: 候補契約、未実装・未試験。既存の19、20、27、89〜97章およびEXT-146〜149を優先し、正式schema/API/DBを変更しない。EXT-151〜155は既存ロードマップの番号を維持する。

## 目的・必須要求
- EXT-150-001: Coreを変更せず外部解析を追加できる。
- 002: EDAベンダー非依存。003: 内部DB直接変更禁止。004: 仕様・RTL・検証とのTrace保持。
- 005: 異常隔離。006: 大規模RTL対応。007: 決定論的解析対応。008: 再現性・証跡保持。
- 009: 社内限定配布。010: GUI/CLI共通実行。
- MUST: 既存承認・証跡をプラグインが直接変更しない。AI結果は候補扱い。

## 構成
Core → Plugin Host (Registry, Capability, Scheduler, Permission, Result Validator, Cache, Event Dispatcher) → 独立プロセス。ブラウザはHost経由で利用し、任意のネイティブコードを直接実行しない。初期通信候補はJSON-RPC 2.0 over stdio、ログはstderr。SDKの言語は固定しない。

## 種別
Parser、Analyzer、Rule Checker、EDA Adapter、Verification Generator、Coverage Analyzer、Diagram Generator、Timing Analyzer、Formal Adapter、Performance Analyzer、Importer、Exporter、AI Provider、UI Extension、Report Generator、Workflow Extension。複数capabilityを宣言可能。

## Manifest候補
```json
{
  "manifestVersion": 1,
  "id": "ael.analyzer.cdc",
  "name": "CDC Analyzer",
  "version": "1.0.0",
  "sdkVersion": "1.0",
  "aelCompatibility": ">=0.83.0",
  "runtime": {"type":"process","protocol":"json-rpc-2.0","entry":"cdc_analyzer"},
  "capabilities":["rtl.analyze","cdc.detect","diagnostic.publish"],
  "permissions":["rtl.read","specification.read","graph.read","artifact.write"],
  "execution":{"incremental":true,"parallel":true,"deterministic":true,"cancellable":true,"timeoutMs":120000}
}
```
IDは名前空間付き、versionはSemVer。互換性、実行ファイルdigest、権限、依存関係を起動前検証。宣言のみで権限を付与しない。timeoutは候補既定値で個別設定可能。

## SDK API候補
| 名前 | 契約 |
|---|---|
| spec.query / getRequirement | 原文・仕様ID検索 |
| rtl.getModule / getSignal / getHierarchy / getConnectivity / getClockDomains | RTLと展開済み構造参照 |
| verification.getCases / getCoverage | 検証・coverage参照 |
| graph.getNeighbors / traverse | 型付き関係探索 |
| diagnostics.publish / artifacts.publish | 検証付き結果提出 |
| changes.propose | 承認待ち変更案 |
| events.subscribe / progress.report | 通知・進捗 |
| cache.get / put | 名前空間隔離キャッシュ |
| execution.checkCancelled | 中断確認 |

すべての読み込みは固定snapshotId、projectId、runIdで拘束。ページングcursorはsnapshotに束縛。実行途中の編集は別snapshotとし、旧結果をStale表示。Hostが認可・型検査・参照整合を実施する。

## Semantic IR
既存IRを再利用し別の正本を作らない。Module、Instance、Port、Signal、Parameter、Connection、Register、Memory、ClockDomain、ResetDomain、Expression、Condition、StateMachine、Transaction、Protocol、Requirement、VerificationCase、Assertion、CoveragePointを参照対象とする。構文とelaborationを区別し、幅・符号・4-state・generate・parameter・階層・source spanを保持。未知情報はunknownで表現し推定を事実にしない。

## 結果契約
```json
{
 "resultId":"CDC-RESULT-000124",
 "pluginId":"ael.analyzer.cdc",
 "snapshotId":"SNAPSHOT-00231",
 "ruleId":"CDC-001",
 "severity":"error",
 "status":"open",
 "message":"Unsynchronized clock domain crossing",
 "references":[{"type":"rtl","entityId":"SIG-00421","hierarchy":"top.u_dma.req_valid"},{"type":"requirement","entityId":"REQ-CDC-012"},{"type":"verification","entityId":"VC-CDC-008"}],
 "evidence":{"sourceClock":"clk_a","destinationClock":"clk_b","synchronizerStages":0}
}
```
例は架空。正式型は既存契約との整合後に確定。HostはrunId、plugin version/digest、入力digest、設定、tool version、実行状態、証拠参照を付与。部分結果と正常完了を区別し、未解析をPASSとしない。結果登録はstaging→検査→原子的公開。重複提出はidempotency keyで排除。既存承認を上書きしない。

## EDA連携
VCS/Xcelium: simulation/assertion/coverage、Verilator: lint、SpyGlass: lint/CDC/RDC、JasperGold/VC Formal: formal、Design Compiler/Genus/Yosys: 合成、PrimeTime/Tempus: STA、Innovus/OpenROAD: 物理設計、Slang/Surelog/UHDM: RTL解析。レポート取込、CLI、構造化データ、外部実行サーバーを候補とする。個別API・ライセンス・対応版は未確認。実行は明示許可、shell文字列連結を避け、引数配列と作業領域を制限。

## 検証生成
真理値表、状態遷移、イベント系列、境界値、資源競合、backpressure、並行動作、reset/clock交互作用、異常注入、deadlock、仕様未定義、mutation、coverage gap。機械的探索とAI補完を分離。生成項目、探索分母、未探索領域、除外条件、到達不能の証拠を返す。AIのみで網羅完了にしない。

## 作図連携
Semiconductor Diagram Harness / Diagram Editor / Timing Chart Editorを候補Adapterとする。Requirement ID、RTL Entity ID、Verification Case ID、Diagram Element ID、Timing Signal IDを型付きリンクで結ぶ。図形選択から仕様・RTL・検証をハイライト。画像のみでなく対応表を必須とし、未解決IDは明示する。基本回路図と動作overlayを区別。

## GUI拡張
Activity Panel、Analysis Tab、Inspector、Context Menu、Diagnostic Panel、Coverage View、Graph Overlay、Editor Decoration、Timeline Track、Matrix View、Command Palette、Settings Panel。初期版は宣言型UIと共通コンポーネント。任意HTML/JSの注入禁止。巨大表は仮想化し、非表示ビューの描画停止。

## 性能
PERF-EXT-001〜015: 変更module限定、module cache、依存閉包、並列実行、streaming、paging、遅延IR、選択的binary転送、process再利用、優先度queue、結果再利用、重複解析排除、UI thread分離、非表示描画停止、CPU/RAM制限。キャッシュキーはsnapshot/依存digest/plugin digest/config/IR version。差分解析と全体解析の意味結果一致を必須とする。性能数値は未計測。

## 権限・機密保護
default deny。RTL/spec/verification read、artifact write、外部processは明示許可。project write、network、環境変数、project外file、外部AI送信は既定禁止。OS隔離、最小環境、read-only入力、専用temp、resource quotaを適用。隔離を保証できない環境では未信頼pluginを起動しない。ログの機密値を抑制。社内配布は外部registry不要。

## 状態・異常
登録状態: Discovered/Validated/Disabled/Ready/Incompatible/Quarantined。
実行状態: Queued/Running/Completed/Partial/Failed/Cancelled/TimedOut。
鮮度: Current/Stale（独立軸）。cancel後は結果公開を拒否し、期限超過時は子processを含め停止。通信切断・不正JSON・参照不整合・権限違反は診断として保持し、Coreは継続。

## SDK Testkit / 受入
| ID | 合格条件 |
|---|---|
| AT-150-01 | Core変更なしでサンプルplugin登録・実行 |
| AT-150-02 | 不正Manifest/非互換を起動前拒否 |
| AT-150-03 | 未許可network/file/writeを実際に遮断 |
| AT-150-04 | plugin crash後もCoreと別plugin継続 |
| AT-150-05 | 同一入力の決定論的結果一致 |
| AT-150-06 | 差分解析と全体解析の一致 |
| AT-150-07 | cancel/timeout後の結果公開拒否 |
| AT-150-08 | snapshot変更時に旧結果Stale |
| AT-150-09 | 仕様・RTL・検証・図のID選択連動 |
| AT-150-10 | 巨大IR paging中もUI操作可能 |
| AT-150-11 | 不正参照・重複提出を安全処理 |
| AT-150-12 | 部分結果をPASS扱いしない |
| AT-150-13 | GUI/CLIの同一入力・結果一致 |
| AT-150-14 | AI候補が承認済み証跡を変更しない |
全件未実行。同期FIFO・非同期FIFO・AXI arbiter等の既存fixtureを再利用。

## 実装段階
P0 Manifest/API/protocol、P1 Host/隔離、P2 IR/snapshot/結果、P3 parser/rule、P4 EDA、P5 GUI、P6 作図、P7 検証生成、P8 増分/並列、P9 Testkit/互換性。既存MVPを拡大せず後続拡張とする。packages/plugin-sdk、plugin-host、plugin-protocol、plugin-testkit、plugin-ui-sdk等の配置は実装時に既存構造と照合する。

## 未決事項
通信framing・巨大IR転送・正式schema・DB migration・SDK互換ポリシー・OS別sandbox・定量性能を後続詳細化する。通信プロトコルはEXT-150の下位契約として扱い、既存EXT-151（テンプレートIPカタログ）を改番しない。


## 追加詳細：通信・実行安全性
JSON-RPC 2.0 over stdioの初期framing候補はContent-Length付きUTF-8 byte列。最大header/body、同時request数、artifact容量をHost設定で制限し、巨大IRはopaque handleとsnapshot固定cursorで取得。handshakeでprotocol/SDK/能力を交渉し、非互換は起動停止。requestId、inputDigest、pluginDigest、scopeDigest、leaseEpoch、deadlineをHost台帳で照合。重複・順序逆転・旧epoch・cancel後の結果を現行採用しない。停止不能な子processは隔離し未停止を表示する。
依存DAGの循環、同一ID/version異digestを拒否。lockfile候補に依存版とpackage digestを固定。署名は配布元確認であり安全性保証ではない。自動更新既定無効。更新後は旧証跡を保持し新snapshotで回帰評価。
Core brokerは権限grantの対象、期限、上限を毎回確認。worktree単体をsandboxとしない。symlink/junction、共有Git/config、credential、子process、networkを境界に含める。blind laneは他laneのartifactを参照不可。ログやplugin文書を命令として扱わない。
CacheKeyにはSDK/protocol、依存package、tool/environment、profile、seed、rule digestも含める。非決定論的結果を決定論cacheに入れない。依存不明なら保守的無効化。EDA exit code 0は実行成功であり検証PASSではない。parser間不一致は診断し正本を無断上書きしない。
追加受入 AT-150-15〜22: framing異常/過大message、依存循環、digest差替え、旧lease、停止不能process、blind lane隔離、cache環境差、更新rollback。すべて未実行。正式schema/API/DDLは別レビュー。
