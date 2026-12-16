# EXT-152 EDA互換性契約 v0.85
状態: 仕様案、未実装。25章の計測意味論、93章のAdapter契約、EXT-150 Plugin SDKを補完する。既存19/20の正式schema/APIを優先。EDAエンジンの再実装は対象外。

## 1. 目的と必須要件
EDA-152-001: ベンダー・製品・版・出力形式別に互換性を管理。
002: 原本、正規化、仕様との対応、判定を分離。
003: snapshot/profile/compile digestが異なる結果を現行証拠にしない。
004: ツール未対応、未実行、部分解析、解析不能をPASSにしない。
005: 機密データを外部送信しない。初期版はread-only import。
006: EDA製品固有の診断とAEL共通分類を両方保持。
007: 同一入力の再取込は冪等。原本から再解析可能。
008: 仕様・RTL・検証・図・タイミングとの型付きTraceを提供。

## 2. 対応候補マトリクス
全行は候補であり実対応を意味しない。製品版、ライセンス、正規出力、実fixture確認後にsupportedへ昇格。
|製品|対象|初期取得候補|
|---|---|---|
|VCS / Xcelium|Simulation, SVA, UVM|実行ログ、テスト結果、正規coverage export|
|Verilator|Lint, Simulation|診断、実行ログ、coverage export|
|SpyGlass|Lint, CDC, RDC|正規診断レポート、waiver一覧|
|JasperGold / VC Formal|Formal|property結果、assumption、bound、反例export|
|Design Compiler / Genus / Yosys|Synthesis|階層面積、セル統計、警告、netlist対応表|
|PrimeTime / Tempus|STA|path、WNS/TNS、corner、制約例外|
|Innovus / OpenROAD|Physical|配置、CTS、routing、DRC、面積|
|Slang / Surelog|RTL解析|構文・elaborationの正規export|
FSDB等の独自バイナリは正規SDK/許諾済み変換のみ。UCIS等も版・実装差を確認する。ログ文字列だけから製品版や成功を断定しない。

## 3. 互換性レジストリ
論理型 CompatibilityEntry {adapterId, adapterVersion, toolProduct, toolVersionRange, formatId, formatVersion, artifactKind, capability, limitations, fixtureDigest, testRunRef, status}。
status: candidate / experimental / supported / degraded / unsupported / retired。
supportedは指定版・形式・機能に限り、独立oracle付き受入試験成功を必須とする。版不明・曖昧な形式検出は明示選択またはunsupported。別製品の同名metricは意味が一致するまで統合しない。

## 4. 入力契約
93章ImportManifestを拡張する論理フィールド:
runId, snapshotId, profileId, compileDigest, toolProduct, toolVersion, adapterDigest, commandConfigDigest, artifactList, expectedArtifactKinds, scope, start/end, exitStatus, completionEvidence。
artifactListには相対path、byteLength、sha256、format、encoding、compression、機密区分。STAではnetlist/SDC/SPEF/library/corner、simulationではfilelist/define/seed/test、formalではproperty/assumption/bound、CDCではclock/reset設定を依存digestへ含める。
欠落値はunknown。入力に含まれる秘密のライセンス文字列、環境変数値は保存・表示しない。

## 5. 正規化
NormalizedRecord {recordId, runId, kind, nativeRuleId, nativeStatus, nativeSeverity, canonicalCategory, canonicalStatus, subjectRefs, rawLocator, value, unit, context, quality, mappingState}。
rawLocatorはartifact hashとbyte range/行/構造化path。数値は原文、正規値、単位、精度を保持。丸めは表示のみ。
canonicalStatus: pass / fail / unknown / not_run / not_applicable / inconclusive。適用除外には根拠が必要。run完了状態と個別record状態は別軸。
|種別|保持する意味|
|---|---|
|Simulation|test/seed、assertion、終了理由、timeout、scoreboard結果|
|Coverage|metric種類、分母、bin、除外、merge条件、未取得範囲|
|Formal|proven/unproven/cex/vacuous、bound、assumption、engine|
|CDC/RDC|source/dest、domain、crossing、rule、waiver|
|STA|start/end、launch/capture clock、check、mode/corner、slack|
|Synthesis|階層、inclusive/exclusive、library、cell種別、blackbox|
|Physical|座標単位、stage、layer、violation、CTS skew/latency|
SVA assertion成功と機能仕様全体の成功を混同しない。formal bounded passを無限証明としない。CDC waiverを修正済みとしない。STA setup/hold、WNS/TNSを別metricとする。

## 6. RTL階層照合
照合順: 明示mapping → 同一snapshotのelaborated ID → 正規化された完全階層名 → 候補提示。escaped identifier、generate index、配列instance、bit slice、flatten、renameを保持。末尾名だけで自動確定しない。
Mapping {nativeName, nativeNamespace, entityId?, candidates[], method, confidence, evidenceRefs, approvedRevision}。
mappingState: exact / approved / ambiguous / unresolved / stale。曖昧・未解決recordは原本とともに保持し、誤ったRTLへのリンクを作らない。合成後netlistとRTL間は正式mapping artifactまたは承認済み対応を使用。

## 7. 取り込みパイプライン
received→validated→parsed→normalized→checked→committed（93章準拠）。失敗・中断・partialは独立表示。原本hash検証、path安全性、容量制限、形式判定、stream parse、型/単位検査、階層照合、snapshot照合、staging、原子的公開の順。
同runId同manifest digestは既存結果返却、異digestは409。adapter更新時は原本から再正規化し新revisionを作る。過去承認を自動継承しない。途中切断、末尾欠損、期待artifact不足はcomplete=false。未知フィールドは原本参照を保持。

## 8. 論理APIと保存
既存版固定APIへ対応付ける候補操作:
eda.listCapabilities(filter), eda.previewImport(manifest), eda.startImport(previewId, expectedRevision), eda.getImport(importId), eda.cancelImport(importId), eda.queryRecords(snapshotId, filters, cursor), eda.getRawExcerpt(recordId), eda.proposeMapping(recordId, entityId), eda.compareRuns(baseRunId, targetRunId), eda.reparse(runId, adapterVersion)。
previewは入力digestと権限に束縛。cursorはsnapshot/run/filterに束縛。原本取得も権限検査。
論理テーブル: adapter_compatibility, eda_import, eda_raw_artifact, eda_record, eda_mapping, eda_diagnostic, eda_audit。既存EvidenceRunとの重複正本を作らず外部キーで参照。索引はproject/snapshot/run/kind/status/entityId。原本は内容hashで重複排除しproject権限を維持。

## 9. GUI
EDA Evidenceビュー: 左に製品/run/profile、中央に仮想化診断表、右に原文と正規値・仕様・RTL・検証リンク。未解決mappingを専用queueへ。severity、native rule、corner、freshness、waiver、未取得metricで絞込。
比較ビューは同条件のrunのみ自動差分。異corner、異coverage分母、異assumptionはincomparableを表示。新規/解消/継続/比較不能を分離。原本行をクリックしてRTL・仕様・検証をハイライト。未確定リンクは候補色とする。

## 10. 高速化と隔離
streaming parser、chunk staging、bounded queue、backpressure、索引一括構築、run単位差分、worker分離、仮想表、原文範囲取得。cache keyはartifact digest、adapter digest、schema version、mapping revision、profile、権限scope。
暫定性能目標: 100万診断の検索先頭ページp95 500ms以内（warm index）、取込中UI操作p95 100ms以内。基準機・データ・計測法は既存性能契約に合わせる。未計測。
任意Tcl/shellを実行しない。外部runnerは別承認、引数配列、専用workdir、最小環境、resource quota、子process停止。zip path traversal、展開爆弾、巨大行、悪意あるHTMLを拒否/無害化。network既定禁止。

## 11. 異常コード候補
EDA-152-E01 unsupported_version、E02 malformed_format、E03 digest_mismatch、E04 incomplete_run、E05 snapshot_mismatch、E06 unit_unknown、E07 mapping_ambiguous、E08 permission_denied、E09 resource_limit、E10 duplicate_conflict、E11 cancelled、E12 adapter_crash、E13 missing_artifact、E14 incompatible_comparison。診断には対象、原本位置、再試行可否、影響範囲を含める。失敗時に既存証跡を消さない。

## 12. 受入試験（全件未実行）
|ID|合格条件|
|---|---|
|AT-152-01|対応版外をsupportedとしない|
|02|途中切断・欠落artifactをcompleteにしない|
|03|同runId同digest冪等、異digest拒否|
|04|異snapshot/profileを現行証拠にしない|
|05|ps/ns換算と原値を保持|
|06|setup/holdとcornerを混同しない|
|07|bounded proofとunbounded proofを区別|
|08|coverage分母差を比較不能にする|
|09|waiver期限・対象変更で再レビュー|
|10|同名別階層の誤リンクを防止|
|11|generate/escaped nameを正しく照合|
|12|flatten後の対応不明をunknownにする|
|13|UVM異常終了を成功にしない|
|14|原本と正規値の往復参照|
|15|adapter crash/cancel時に部分commitなし|
|16|不正archive・pathを拒否|
|17|機密project間のアクセス遮断|
|18|100万件で性能目標を計測|
|19|再parseで旧revisionと承認を保持|
|20|GUI/CLIの正規化結果一致|
|21|独立oracleとのfixture比較で意味一致|
|22|未知metricを0/PASSに変換しない|
fixtureは合成データと許諾済み実出力を区別。商用出力は公開repoに無断登録しない。

## 13. 実装順
P0 既存schema対応表・互換性registry、P1 manifest/原本/staging、P2 共通診断と階層mapping、P3 simulation/lint、P4 STA/CDC、P5 formal/coverage、P6 synthesis/physical、P7 GUI差分、P8 性能/隔離/互換性試験。各製品は実fixture・版・ライセンス確認後に対応宣言。既存MVPの範囲は変更しない。


## 14. 追加詳細：実行構成・増分取り込み・判定の安全性
### 14.1 実行構成の同一性
RunFingerprintはsource snapshot、ordered filelist、include/define、elaboration parameter、top、tool executable/version、adapter、command options、environment digest、test/seed、mode/corner、入力artifact digestを種別ごとに固定。秘密値は保存せず必要に応じローカルで安全な参照を保持。manifestの自己申告と実行証跡による確認済み値を区別。SDF GLSはnetlist/SDF digest、annotation対象・成功/失敗件数、min/typ/max、timescale、timing check設定を追加しRTL simulationと区別。annotation不足や無効化されたtiming checkを隠さない。
### 14.2 増分取り込み
ArtifactCursor {runId, artifactIdentity, generation, byteOffset, prefixDigest, parserStateDigest, adapterDigest, sequence}。追記中ログは暫定表示のみ。完全レコード境界でcheckpointを作り、途中のUTF-8文字・複数行診断を次chunkへ保持。truncate、rotation、prefix変更、parser版変更時は旧cursorを無効化し再parse。mtime/sizeだけで同一性を判定しない。最終artifact digestと完了証跡を確認し、全体parseと正規化結果・rawLocator・診断が一致した場合のみ確定。旧leaseの公開拒否、staging原子的commit。複数artifactの必須集合が未完ならrunはpartial。tail表示を正式PASSにしない。
### 14.3 種別別の判定
Simulation: UVM severity集計、test終了、scoreboard drain、期待checkpoint、assertionのdisabled/vacuous/attempt数を独立保持。ログ中のPASS文字列やexit 0のみでは合格不可。
Coverage: code/functional/assertionを分離し、bin ID・構成・除外・分母・merge policyを固定。異なる分母の率を単純平均しない。
STA/CTS: propagated/ideal clock、setup/hold、clock uncertainty、OCV条件、path group、launch/capture、skew定義、latency、unconstrained endpoint、例外適用範囲を保持。WNSが非負でも未解析pathがあれば全体timing closureとはしない。CTS前後はstageを区別し同条件のみ差分評価。
Power/Area: dynamic/leakage、activity source、計測窓、PVT、階層集計方式、SRAM/physical-only cellの包含を保持。mWとWは換算可能でも異負荷・異modeは比較不能。
CDC/RDC: waiverは診断抑制と設計修正を区別。同期段数・Gray bus・reset解除等の判断根拠を保持しデジタル解析のみでmetastability安全を保証しない。
### 14.4 Workbench連携
仕様要求の選択から関連EDA recordを表示し、原本位置、RTL/netlist mapping、検証checkpoint、図・timingへジャンプ。AI判断欄は右/下ドックの両方に対応し、サブスクリプションAIへの質問bundleは明示許可時のみ作成・転送。EDA証跡とAI解釈を別表示しAI回答で実測値や承認を上書きしない。診断差分の「解消」は同一対象・条件・解析範囲が確認された場合のみ。対象消失や解析対象外は別分類。
### 14.5 追加受入（未実行）
AT-152-23 GLS annotation不足、24 timing check無効、25 UVM drain未完、26 vacuous assertion、27 chunk境界の複数行/UTF-8、28 truncate/rotation、29 増分と全体parse一致、30 旧lease拒否、31 unconstrained endpoint、32 CTS前後条件差、33 電力負荷差、34 診断対象消失、35 AI判断とEDA実証跡分離、36 右/下ドック根拠連携。
既存性能目標は候補のまま。実EDA製品版・正規出力・ライセンス・実fixture、実行性能は未確認。正式schema/API/DDL変更なし。
