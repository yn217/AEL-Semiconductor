# EXT-151 テンプレートIPカタログ v0.84

状態: 仕様案・未実装。ロードマップ151。EXT-120のIP再利用、EXT-150 Plugin SDK、既存検証ライブラリを補完する。カタログは設計資産の再利用と検証義務の具体化を担い、RTL生成を必須としない。

## 1. 要求
- IP-001: テンプレート、実装、プロジェクト内インスタンスを別IDで管理する。
- IP-002: 仕様、RTL、検証義務、SVA、UVM、図、タイミング、制約、根拠を同一リリースに束ねる。
- IP-003: パラメータ、プロトコル、クロック、リセット、電源、性能、ライセンス、適用範囲を明示する。
- IP-004: 適用条件不明を適合と判定しない。AI推定は承認済み契約と区別する。
- IP-005: 既存RTLとの対応付けとテンプレートからの新規仕様作成の両方を支援する。
- IP-006: リリースは不変。更新は差分プレビューと承認を経る。既存成果を暗黙に変更しない。

## 2. 初期カタログ
|種類|主要パラメータ|必須検証義務|
|---|---|---|
|同期FIFO|幅、深さ、FWFT、同時push/pop方針|空満、境界、wrap、同時操作、reset|
|非同期FIFO|幅、深さ、同期段数、reset方針|Gray遷移、CDC、独立reset、クロック比、満空遅延|
|Arbiter|入力数、固定/RR/weighted、lock|同時要求、公平性条件、lock解除、無要求|
|CDC|level/pulse/handshake、同期段数|パルス消失条件、再収束、reset、転送間隔|
|AXI bridge|ID幅、データ幅、outstanding、burst|AW/W独立、backpressure、ordering、error、境界|
|DMA|チャネル、descriptor、burst、outstanding|完了、abort、部分転送、エラー、残留要求|
|NoC router|ポート、VC、routing、credit|credit保存、競合、順序、deadlock条件|
|Cache|容量、way、line、write policy、MSHR|hit/miss、eviction、refill競合、dirty、flush|
|Register block|幅、access、reset、side effect|RO/RW/W1C、byte enable、同時HW更新|
|Clock/reset|gating、reset同期、domain|enable安定、解除順序、停止再開|
|ECC|方式、データ幅、訂正能力|単一/複数bit誤り、訂正、検出不能条件|
|Width converter|入出力幅、endianness|部分beat、byte mapping、stall、flush|

上表は検証の出発点であり、全項目が全構成に適用されるわけではない。

## 3. データ契約
型は既存共通ID・Traceモデルに適合させる。以下は論理型。
```ts
type TemplateRelease = {
 templateId: string; version: string; digest: string;
 kind: string; status: "draft"|"reviewed"|"approved"|"deprecated"|"revoked";
 parameters: ParameterDef[]; constraints: Expr[];
 ports: PortContract[]; assumptions: ContractRef[];
 guarantees: ContractRef[]; obligations: Obligation[];
 artifacts: ArtifactRef[]; dependencies: ReleaseRef[];
 license: string; provenance: EvidenceRef[];
};
type ParameterDef = {
 id: string; type: "integer"|"boolean"|"enum"|"bitvector";
 default?: unknown; domain: unknown; unit?: string;
};
type Obligation = {
 id: string; requirementRefs: string[];
 applicability: Expr; stimulusAxes: string[];
 oracleRefs: string[]; coverageRefs: string[];
 evidenceRequired: string[];
};
type Binding = {
 id: string; releaseDigest: string; snapshotId: string;
 instanceRef: string; values: Record<string,unknown>;
 portMap: Record<string,string>; overrides: Override[];
};
```
Exprは既存DSLへの参照または型付き式。任意コード実行は禁止。ArtifactRefは内容hash、種類、URI、機密区分を保持。Overrideは理由、影響、承認者、承認時snapshotを必須とする。パラメータ値とポート幅はelaboration後の値で照合する。未知値を0に置換しない。

## 4. 適用アルゴリズム
1. RTL snapshotと対象階層を固定。
2. IP種別候補をポート、構造、意味情報から検索。名前一致だけで確定しない。
3. バージョン、依存、ライセンス、利用権限を解決。
4. パラメータ型、範囲、相互制約を検査。
5. ポート方向、幅、符号、domain、プロトコルを照合。
6. 環境assumptionを評価し、適用義務を展開。
7. 既存仕様・RTL・検証項目との対応を候補として提示。
8. 不一致、未確定、重複、未検証を一覧化。
9. 承認された差分だけを原子的に保存。

適合判定は compatible / incompatible / unknown / conditional。検証状態は別管理し、適合をPASSと混同しない。義務の適用判定は applicable / excluded / unknown。excludedには根拠と承認が必要。探索打切りはunknown。

## 5. FIFO具体例
DEPTH=16、DATA_WIDTH=32、同一クロック、通常read方式の例。空時同時push/pop、満杯時同時push/popの許可はテンプレートvariantで明示し、固定的に推定しない。
occupancyの不変条件は0..DEPTH。accept_push/accept_popは契約上の受理条件から求め、次状態はreset優先順位を含めて定義する。検証軸はoccupancy={0,1,DEPTH-1,DEPTH}、push/pop要求、reset、stall。到達性と受理条件で組合せを評価する。DEPTH=1では境界の重複を統合するが義務IDとの対応は保持。非同期FIFOに同期FIFOの同一cycle oracleを流用しない。

## 6. API（論理操作）
|操作|入力|出力|
|---|---|---|
|catalog.search|kind, constraints, cursor|候補、適合根拠、次cursor|
|catalog.getRelease|templateId, version/digest|不変release|
|catalog.validate|release|診断、依存解決結果|
|catalog.match|snapshotId, instanceRef|候補、未確定項目|
|catalog.previewBinding|releaseDigest, snapshotId, values, portMap|差分、義務、診断|
|catalog.commitBinding|previewId, expectedRevision, approval|bindingId, revision|
|catalog.previewUpgrade|bindingId, targetDigest|影響範囲、差分|
|catalog.expandObligations|bindingId, scope, budget|義務、未探索領域、継続cursor|

previewはsnapshot、release、入力hashに束縛し、古いrevisionは拒否。commitはidempotency key対応。Plugin SDK経由の外部カタログは同じ検証を通す。

## 7. 保存・索引
template_release(template_id,version,digest,status,manifest_ref)、template_artifact(digest,artifact_id,hash)、template_dependency(digest,required_digest)、ip_binding(binding_id,project_id,snapshot_id,instance_id,digest,revision)、binding_obligation(binding_id,obligation_id,applicability,evidence_state)、binding_override、catalog_audit。releaseの一意制約、外部キー、project境界を強制。索引はkind、protocol、digest、instance_id、obligation_id。大規模義務はページングし全件をブラウザに送らない。cache keyはrelease digest、snapshot、parameter hash、解析器version、権限scope。変更影響を受けたbindingだけ無効化。

## 8. GUI
左にカテゴリと検索、中央にIP候補、右に契約・適用条件・検証義務。適用画面は既存仕様/RTL/検証ビューと連動し、候補・確定・未対応を区別。ポート対応表、パラメータ差分、真理値表、動作組合せ、図、タイミングを切替可能。アップグレードは旧新比較、削除義務、追加義務、根拠失効を表示。承認前は既存プロジェクトを変更しない。

## 9. 異常処理
CAT-001 release不在、002 digest不一致、003 依存循環、004 型/範囲不正、005 ポート不一致、006 assumption未確定、007 revision競合、008 権限不足、009 ライセンス不適合、010 展開予算超過、011 artifact欠損、012 revoked release。エラーは対象ID、根拠、修正候補、retry可否を返す。部分結果は完全結果と区別。revokedは新規適用禁止、既存bindingに警告。外部取得失敗時は検証済みローカルdigestのみ利用可能。

## 10. 受入試験
|ID|試験|合格条件|
|---|---|---|
|AT-151-01|同一release再読込|digestとID一致|
|02|FIFO深さ境界|DEPTH=1/16で義務を欠落させない|
|03|不正パラメータ|保存拒否、原因表示|
|04|幅/方向不一致|適合扱いしない|
|05|CDC assumption不明|unknown維持|
|06|同名異種RTL|自動確定しない|
|07|版更新|旧binding不変、差分提示|
|08|依存循環|解決停止、循環経路提示|
|09|証拠欠損|PASS禁止|
|10|同時編集|古いpreview拒否|
|11|権限分離|他projectの機密資産を返さない|
|12|予算超過|未探索領域を保持|
|13|再実行|同一入力で義務ID安定|
|14|差分解析|無関係bindingの再計算なし|
|15|取消/障害|部分commitなし|
|16|FIFO variant変更|同時操作のoracle差分を検出|
|17|失効release|新規適用拒否、既存警告|
|18|図/RTL/検証リンク|同じsnapshotの対象へ移動|

性能目標案: 1万releaseのローカル索引検索p95 200ms以内、1万義務の初期表示p95 500ms以内（先頭ページ、warm cache）。基準環境・計測方法は既存性能契約に合わせて確定する。未計測はPASS不可。

## 11. 実装順
P0 型・schema・fixture、P1 immutable registry、P2 FIFO/Arbiter/CDCの契約、P3 matching/preview、P4 義務展開とTrace、P5 GUI、P6 upgrade/監査、P7 外部Pluginと追加IP、P8 性能・異常系試験。各段階は対応受入試験の証拠を残す。既存仕様との全件相互レビューおよび実装試験は未実施。


## 12. 適用根拠・展開・派生の追加詳細
15章の観点ライブラリと31章fixtureを参照。仕様原文の明示事実を期待値の根拠とし、RTL抽出構造はmapping候補に限定する。requiredFactsをtrue/false/unknownで評価し、矛盾や未解決roleはunknown。除外には根拠と承認が必要。instance/profile単位でbindingし別構成へ流用しない。規格版・利用許諾・根拠位置を保存する。
義務展開は型付き条件partitionと時系列イベントを既存組合せIRへ変換。未定義期待はTBDと質問候補。SVA/checker生成はdraft、独立Oracleとmutation検査を経る。高次必須組合せをpairwiseのみで省かない。重複は意味同一性を確認し、異なるcheckpointを保持。展開件数を網羅率にしない。
既存DEPTH=8同期FIFO fixtureではFull同時read/write時readのみ受理、post occupancy=7。拒否writeのpointer/memory保持、read pointer更新、data/valid観測を別checkpointとする。他variantへ強制しない。AXI Liteのburst/ID不適用、MSHR merge方針未定義、NoC credit同時更新も個別根拠を要求する。
社内派生はnamespaceと上流digest、差分を保存。複数templateの競合は明示選択。更新で旧証跡を削除しない。展開cacheにはprofile、rule/engine版、依存digestを追加。依存不明は保守的無効化。staging検証後に原子的公開、旧lease拒否。外部取得既定無効。
GUIは既存比較ビューおよびAI判断右/下ドックと連携。適用、未決、除外、生成、承認、実行証跡を別表示。大規模展開はlazy paging、取消、未処理範囲保持。
追加受入 AT-151-19〜26: 未定義期待TBD、Full同時動作のcheckpoint分離、AXI Lite除外承認、高次組合せ維持、profile差、派生競合、旧lease拒否、AI判断ドックとの根拠連携。全件未実行。既存性能目標は候補のまま維持。
