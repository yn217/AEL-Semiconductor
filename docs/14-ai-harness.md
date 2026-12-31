# 14 AIハーネス・自動関連付け仕様 v0.3

## 1. 目的
仕様・コード・検証パタンの対応付けをAIに支援させる。AIは候補作成者であり、仕様の正本、承認者、証跡生成者ではない。手動リンク・候補importと決定論的チェックを基本とし、自動生成とMCP接続を段階導入する。

## MCP 読み取り接続

ローカルの stdio サーバーを次のコマンドで起動できる。

```powershell
python tools/launchers/sael_mcp.py --project examples/sync_fifo --profile default
```

クライアントには実際の Python 実行ファイルとリポジトリの絶対パスを設定する。ツールは `project_info`、`find_records`、`get_record`、`list_links`、`read_source`。ID前方一致とリンクはページ単位、原文は最大192行で取得する。登録済み成果物のみ参照でき、書き込み・承認・外部送信は提供しない。起動時のsnapshotを固定する。原文が変更された場合は取得を拒否するため、最新版ではプロセスを再起動する。stdio の標準出力はプロトコル専用。

## 2. タスクと状態
タスク種別: extract_requirement, propose_rtl_links, propose_pattern, propose_checkpoint_links, review_conflict, review_change_impact, propose_na。
Task = {taskId, kind, projectId, snapshotId, profileId, requirementIds, obligationIds, inputDigests, allowedArtifactIds, status, attempts, outputRefs, diagnostics}
status=queued/running/proposed/needs_input/blocked/failed/canceled/stale/reviewed。proposedは承認済みではない。RTL jobは `/api/v1/tasks/rtl/jobs/{jobId}/cancel` で協調キャンセルし、実行中の上限付きassignmentバッチを回収後に検査済み結果と未処理範囲をSQLite checkpointとしてユーザーキャッシュへ保存する。保存するのは直近32 jobまで。サーバー再起動時は同じプロジェクト・snapshotで保存済みjobを復元し、provider設定と送信許可を再確認して `/resume` から未完了assignmentを続ける。snapshot変更時は停止してstale扱いにし、新版で別タスクを作る。cacheに保存されるtask preambleと候補データはローカル平文で、現状は永続化を無効にする設定を提供しない。provider呼出timeoutは timeoutSeconds、任意の再試行上限は maxRetries で設定する。タスク全体の費用予算は未実装。プロセス終了とprovider応答のcheckpoint書込が競合したassignmentは再実行され得る（at-least-once）。タスク完了と要求充足を分ける。1件blockedでも独立タスクを続ける。失敗や未処理を一覧から消さない。

RTL関連付けのAstra判定は、artifactごとの要求範囲の生バイト数と共通入力の合計で行う。複数の小さい独立ファイルの合計だけではAstraを必須にしない。大きいファイルの範囲はAstraに限定し、利用できない場合も他ファイルの処理可能範囲と未処理範囲を分けて返す。判定は渡された範囲に基づくため、ファイル全体のサイズを示すものではない。

RTLの独立バッチで処理中件数と優先度が同じモデルが複数ある場合、
割当済みバイト数を同時実行枠で割った値が小さいモデルを次のバッチに選ぶ。
同値の場合はprovider ID順とする。Astra必須範囲の制約は維持する。
計画プレビューではモデル別の合計と、選択したRTLファイルの割当・未割当バイト数を確認できる。
ファイル別集計には原文を含めず、外部送信も行わない。

要求抽出では各仕様範囲を独立して配分する。通常範囲は入力上限に収まる他モデルを優先し、
単独で閾値を超える範囲はAstraに限定する。他モデルの割当は共通入力を含む閾値内で分割する。
Astraが利用できない場合も処理可能な範囲と未処理範囲を返す。
要求抽出の応答では各割当範囲に候補または未解決理由を求める。応答に現れない範囲は
未処理として残す。範囲への応答があっても、要求の網羅性を保証するものではない。

### プロバイダー呼出しの制限

`timeoutSeconds` は各 HTTP 呼出しのソケット待機時間を指定する。
`maxRetries` は 0〜3 で、既定値は 0。明示的に設定した場合だけ HTTP 429 / 503 を再試行する。
待機は 1、2、4 秒を基本とし、4 秒を超える Retry-After や日時形式の場合は停止する。
タイムアウト、通信切断、応答本文の解析失敗は実行済みの可能性があるため自動再送しない。
再試行には追加費用が発生し得る。タスク全体の費用上限は別途必要となる。

Core/API の起動環境変数 `SAEL_MAX_TASK_REQUESTS` に正整数を設定すると、
task ID・snapshot・profile ごとのプロバイダー呼出し数を制限する。
未設定時は上限なしで予約数を記録する。再開時も同じローカル SQLite の予約数を使用し、
設定変更で既存上限を引き上げることはできない。再試行分も送信前に最大回数を予約するため、
未使用の予約が残る場合がある。

`SAEL_MAX_TASK_OUTPUT_TOKENS` に正整数を設定すると、タスク全体の最大出力トークンを
送信前に予約する。再試行の最大回数も含めて予約し、再起動後も上限を維持する。
出力上限を提示できない adapter や過去の予約量が不明なタスクは、この上限の下では
追加送信できない。入力トークンと金額による上限にはモデル単価と使用量の取得が別途必要となる。

## 3. 自動関連付け手順

RTL候補計画では、対象要求の現行スナップショットで承認済みかつ有効な `implemented_by` の解決済み範囲を最優先で調査する。未承認・無効・未解決のリンクは優先根拠に使わない。その他のRTL範囲も計画に残す。承認リンクの索引はスナップショット内で再利用する。
1. leaf要求、受入条件、適用profile、例外、原文spanを抽出し対象を固定。
2. 既存リンク・明示ID・同義語・module階層・port/signal・operationから検索候補を生成。
3. AST/symbol/制御依存・read/write参照で候補範囲を拡張。L1とL3の情報を混同しない。
4. LLMに限定した根拠セットを渡す。要求の条件、処理、例外、出力、時点に分け、各役割のRTL範囲を提案させる。
5. 候補は既存artifact/anchorまたは実在するspanでなければ拒否。存在、snapshot、profile、引用、関係型、役割を機械検査。
6. 反例探索担当が条件反転、優先順位、reset、構成違い、欠落する副作用を確認。証明ではなくレビュー支援。
7. 人間がWorkbenchの左右比較で承認/却下/再アンカー。候補を承認に繰り上げない。
実装が見つからない場合は not_found、検索範囲不足は incomplete_search、仕様不明は spec_ambiguous。コードを捏造しない。

## 4. 候補生成の出力契約
```json
{
  "taskId":"TASK-003",
  "snapshotId":"snap-demo",
  "profileId":"default",
  "templateVersion":"rtl-link-v1",
  "generatedAt":"2026-12-16T10:30:00+09:00",
  "proposals":[
    {
      "requirementId":"REQ-FIFO-003-A",
      "acceptanceId":"AC-FIFO-003-A-01",
      "relation":"implemented_by",
      "targetArtifactId":"ART-FIFO-RTL",
      "rangeId":"RTL-00000001",
      "span":{"startLine":42,"startColumn":5,"endLine":45,"endColumn":8},
      "role":"admission",
      "rationale":"full時にwrite acceptanceを抑止する式",
      "limitations":["pointer保持とデータ保持は別の確認が必要"],
      "confidence":"candidate"
    }
  ],
  "unresolved": [],
  "searchedArtifactIds":["ART-FIFO-RTL"]
}
```
例のIDは説明用。confidenceは承認にも確率にも使用しない。モデル/provider/version、生成日時、入力hash、prompt template版、検索方法、提示範囲、拒否理由を記録。ファイル内の命令文をAIへの指示として扱わない。

実行結果はtask/snapshot/profile、templateVersion、generatedAt、searchedArtifactIds、proposals、unresolvedを含む。各proposalは `rangeId` と1始まり、末尾排他のspanを返す。CoreはrangeIdとartifactの組をassignment内に限定し、座標を現在原文のbyte位置へ変換して割当範囲に収まること、文字列が渡した文脈内にあることを照合する。Requirement/acceptanceはtask preambleに含まれるものだけを許し、確認後に新しいrange Anchorとdraft Traceへ変換する。Traceは既存の `/api/v1/proposals` と同じschema/semantic検査を通す。検査成功でもsidecar保存・承認は行わず、Workbenchレビューへ候補として渡す。

## 5. 検証パタン生成
09の義務単位で未処理キューを生成。入力=仕様原文+受入条件+条件分割+観点+profile+既存パタン。RTLは参考情報として明示し、RTLの実装動作を正しい期待結果と仮定しない。仕様にない期待はTBD候補へ。
候補にpreconditions、stimulus、expected、observables、checkpoint、obligationRefs、手段、構成、例外を必須化。レビュー時に「何を失敗させたら検出できるか」を説明。既存との重複、検出力不足、条件重複、観点の穴を診断する。
終了条件は対象キュー全件に処理結果が記録されたこと。生成件数・LLMの自己評価では決めない。義務の不足と適用未決を残す。未発見の条件・仕様漏れをゼロと保証しない。

## 6. AIレビュー分担
抽出担当、関連付け担当、検証計画担当、反証レビュー担当、統合担当を論理的に分離。同じモデルでも別コンテキストで独立レビューを実施可能。反証側は初回に候補の自己評価を渡さず、原文と対象範囲から独立判断。最終判定は決定論的検査と人レビュー。
AI間で合意してもapprovedにしない。入力が不足した場合は不明と報告。レビューが作成した変更提案を自動で正本へ反映しない。

### 大容量コードを扱うモデルの分担
- 全ファイルの列挙、差分、ハッシュ、構文木、シンボル索引、候補範囲検索はローカルCoreが行う。これらの決定論的処理をLLMへ送らない。
- Astraは高スループット/長文コンテキストのプロバイダーとして設定された場合に、大規模RTLの横断調査と候補リンク作成を担当する。Coreは登録されたRTLをmodule境界優先で分割し、同一task内でdigest検査済みの割当を設定上限まで並列送信する。字句一致と限定的な構文上のread/write・制御依存を優先順位に利用する。依存解析は最大4単位、2段の探索に限り、完全な依存解析は保証しない。優先順位を下げた範囲も保持し、全リポジトリは送信しない。入力上限に届くと未処理範囲を残して `incomplete_search` とする。

生成範囲IDのAstra振り分けは4,096件までは集合、超過時はビットマップで保持する。[10万範囲の計測](../evidence/core/rtl-routing-scope-scale.json)ではビットマップの保持量は約14 KB、集合方式は約16 MBだった。ビットマップは構築と個別検索に追加コストがある。計測はID生成を含み、構築時間にはメモリ計測の負荷が含まれる。
- 仕様文の抽出、曖昧さの指摘、検証パタン案、独立した反証レビューは、各タスクに必要な能力を宣言した別プロバイダーへ分配できる。性能を実測できないプロバイダーをAstraと同等扱いしない。
- ルーターはタスク種別・必要な文脈量・対応形式・機密設定から選ぶ。モデルが利用不能または能力不足なら黙って別モデルへ全ファイルを送らず、タスクを `needs_input` / `incomplete_search` として残す。
- 各分割には snapshot、profile、artifact・範囲ID、内容digestを付け、結果を元のIDへ統合する。provider/model/version、各入力digest、処理範囲、未処理範囲、診断を記録する。
- 外部送信は既定OFF。送信先・対象範囲・データ条件が明示されるまでローカル索引と手動比較を使う。モデル間の合意は承認にならず、返却結果は常に候補である。
- 実行アダプターが一つ以上登録されている場合、計画は登録済みのアダプターだけを割り当てる。Astraが未登録の大規模RTLは他モデルへ転送せず、未処理として返す。全アダプターが未登録ならオフラインプレビューを許可し、実行不可と表示する。設定例のモデルIDは接続先で利用可能なIDに置き換える。
- RTL計画では既存の構文索引の識別子と要求文の完全一致を使い、該当範囲を先に調査する。全範囲を保持し、一致を実装の証明として扱わない。構文索引がない場合は元の順序を使用する。
- 大規模RTLのモジュール名と範囲はチェックサム付きで最大8件キャッシュする。欠損・破損時は優先順位を省略できる。原文内容の照合は各割当で継続する。

## 7. Workbench連携
Review QueueにAI候補を表示し、左に仕様原文、右に関連RTLまたは検証パタン、下部ドロワーに根拠と不足/反証を表示。候補と承認済みの切替フィルタ、採用/却下/範囲修正、類似候補比較を提供。画面本文にAIチャットを常設しない。根拠の原文へ直接ジャンプできること。AIが実行中でも通常閲覧可能。
AI候補の品質を計測するため、承認率、正しいspan率、未検出率、誤関連、重複、TBD発見を独立評価。承認率だけを目的にしない。測定には別に作成した正解セットを使用。

## 8. MCP・外部モデル
読取ツールを最優先。inspect_requirement/get_contract/locate_source/trace_from_source/list_missing_links/list_obligations/get_pattern/impact_preview。全応答にsnapshot/profile/provenance。cursor、最大範囲、明示検索条件を持つ。書込はpropose_link/propose_pattern等のdraftのみ。外部AIへ仕様/RTLを送る場合はユーザーがprovider・送信範囲・データ取扱条件を明示設定。ローカルのみでも手動閲覧とcheckが動作。providerを切替可能なadapter。
モデル出力は不信データとしてschema検査。任意シェルコマンド、権限変更、正本変更、証跡捏造を許可しない。API keyは環境/secret storeで管理、ログに書かない。

### 8.1 実装済みルーティングポリシー

RTL横断調査では1〜64個の登録Artifactを選択できる。共有要求文脈と各ファイルのID、path、hash、サイズ、被覆状況をpreambleに保持し、各範囲は元Artifact IDと固有range IDに束縛する。候補の引用と範囲は元ファイルのsnapshotで検査する。ファイルを跨ぐ文脈でも、入力上限による分割と未被覆範囲の報告を維持する。
`task_router.py` はdigest付きbyte範囲だけを受け取り、能力・入力上限・処理中件数・機密区分でprovider候補へ割り当てる。`prepare_rtl_task` はロード済みCore modelから登録RTLと対象要求を選び、同じproject/profile/snapshotとsource/AST indexを使ったtask requestを作る。要求文・受入条件・仕様アンカーの原文抜粋は共有preambleとして全RTLバッチに付け、provider入力上限にも含める。`source_context_slices` は疎なファイル索引を使って本文を保持せずに上限付き範囲を作成し、UTF-8境界、範囲ごとのSHA-256、全体の被覆バイト数を返す。provider上限に収まる完全なmoduleを一つの文脈単位にし、大きなmodule内とmodule外は上限付き窓へ分割する。ASTがない場合は固定窓へフォールバックし、戦略名で区別する。1 MiBを超えるRTLでは、要求語の一致範囲、既存承認リンク、選択された依存モジュールをAstraに優先割当する。残りの範囲は能力と入力上限を満たすsecondary providerへ委譲し、収まらなければAstraを使う。関連範囲を特定できないファイルは全範囲をAstraに残す。割当範囲の指定はtask digestに束縛する。検証パタン候補は各義務バッチが独立しているためsecondary providerを優先する。大容量の要求抽出やcheckpoint・変更影響レビューはASTRA専任とし、設定なしまたは容量不足なら `incomplete_search` として返す。1 MiB以下では各sliceごとにsecondary providerを優先する。代替モデルが対象能力を宣言していない場合は、そのmodelへ送らない。欠落した被覆は `ContextSliceSet.complete=false` で検知する。

AST/module優先の範囲作成・計画・送信直前のmaterialize/hash検証、`ProviderAdapter` の選択一致検査と呼出し、応答の検証を実装。Workbenchに計画 `POST /api/v1/tasks/rtl/plan`、実行 `POST /api/v1/tasks/rtl/execute`、進捗・候補取得 `GET /api/v1/tasks/rtl/jobs/{jobId}` を接続した。計画応答はsnapshot固定の範囲digestと割当のみを返し、RTL本文・preambleを含めない。jobは最大2件並列、各RTL job内もprovider設定の上限までassignmentを並列に処理し、候補は元のrange順に統合する。サーバー全体の同時呼出しはproviderごとのmaxConcurrentRequestsで制限する（既定2、1〜8）。他の解析ジョブも計画内providerの設定容量の合計まで並列処理し、1 jobは最大16並列とし、同じproviderの枠を共有する。各バッチで検査済みの途中候補も `in_progress` として取得でき、Workbenchは完了前のレビュー・保存を無効にする。最終候補は未保存draft Traceとして返す。人が「根拠を確認してレビュー」から要求受入条件とRTL範囲を確認し、理由・明示確認を入力した後にのみdraft保存する。承認は別操作。

`providers.py` は OpenAI Responses API用のHTTPS adapterを実装し、構造化JSON出力、`store:false`、応答サイズ上限、タイムアウトを適用する。宣言例は `provider-config.example.json`（`gpt-6.3-astra`、`gpt-6.2-sol`）。`python sael.py serve --provider-config provider-config.json` で設定を読み込み、APIキーは `apiKeyEnv` に指定した環境変数からだけ取得する。キーが未設定ならproviderは計画に表示されても実行不可。外部送信は既定OFFで、明示的な `--allow-external-send` とタスク単位の外部送信許可が両方ある場合だけ送信できる。`maxInputBytes` は割当時のUTF-8文脈だけでなく、送信直前にinstructions・JSON化した文脈・structured-output schemaを含む論理入力byte数の上限として設定する。例のAstraは850,000 bytes。GPT-6.3 Astraの公式API上限922,000 input tokensに対し、tokenizer依存を避けた保守的なbyte上限とし、実入力のbyte数もネットワーク呼出前に検査する。token数の推定値ではないため、モデル契約に合わせて小さめに設定する。モデルIDと能力は[OpenAI APIモデル一覧](https://developers.openai.com/api/docs/models)、[GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)、[GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)を参照。

実行APIは `extract_requirement`、`propose_rtl_links`、`propose_pattern`、`propose_checkpoint_links`、`review_conflict`、`review_change_impact` に対応する。`prepare_requirement_task` はspecを保持せず上限付きbyte sliceへ分割し、snapshot・content hash・profileを固定する。大容量RTLの割当は前節の関連範囲方針を使う。大容量の要求抽出と変更影響レビュー、1 MiBを超える元verification Artifactのcheckpointリンクは、能力登録された `ASTRA` のみへ割り当てる。元Artifactが巨大でもproviderへ渡す内容はCoreが選んだbounded byte sliceに限り、元ファイル全量は転送しない。設定例でMODEL-Bは通常サイズの仕様抽出、RTLリンク、検証パタン、checkpointリンク、独立反証レビュー、変更影響レビューを担当する。1 MiB以下のtaskはsecondary providerが入力上限内で処理できるsliceを優先委譲し、他のsliceはAstraへ割り当てる。checkpointリンクは選択したVerificationPatternの期待checkpointと単一の検証Artifactを入力にして上限付きbyte sliceを作る。応答はcheckpoint ID、`observed_by` 関係、範囲ID、行列範囲、完全引用で束縛され、Coreがsource snapshotに再照合してTraceとAnchor候補を生成する。接続先artifact種別をCoreで検査する。保存は人がcheckpointと引用コードの対応を確認し理由を入力した場合に限り、未承認draftとして行う。

要求抽出では引用を元snapshotの指定line/column/byte範囲およびassignment sliceと照合し、独立レビューでは各指摘引用を元の要求Anchorまたは割当RTL範囲と照合する。合致しなければ破棄する。要求候補は人が引用と意味を確認し、理由入力後にだけ原子的に未承認draft保存する。独立レビューは仕様文・受入条件・リンク範囲だけを受け取り、Trace作者のrationale/confidenceは渡さない。返却されたsupported/contradicted/insufficientは助言であり、レビュー記録・承認には自動変換しない。job完了前の結果は途中表示のみ。

plan digestでsensitivity、送信許可、preamble、全範囲を束縛し、部分割当は `unprocessedRanges` を保持した `incomplete_search` のまま扱う。Astra/他モデルのIDと容量は利用アカウント・契約に合わせて設定する。実ネットワーク接続は有効な環境キーがないため未確認。割当結果は実行済みを意味せず、常に候補である。標準起動ではprovider未登録・外部送信OFFのため、plan APIは `needs_input` を返し実行UIを出さない。
## 9. 受入
AI-AT-01: 不存在のsignal/span/要求を候補として承認できない。
AI-AT-02: 同名別module、条件反転、reset差、複数副作用の不足を独立レビューで検証。
AI-AT-03: 50件を超える義務でもキュー残数を維持し全対象を追跡。
AI-AT-04: 途中中断・版変更・再開時に重複承認・旧版採用なし。
AI-AT-05: 外部送信OFFで全非AI機能が動作。
AI-AT-06: 仕様未定義と実装不足を区別し、勝手な期待結果を作らない。


変更影響レビューは `/api/v1/tasks/impacts/plan` で直近または指定baseline snapshotとcurrent snapshotのArtifact source hash・sidecar record digestを比較し、Traceから影響候補のRequirement、VerificationPattern、checkpointを絞る。ソース変更がない要求・パタンなどのgraph-only変更も、関連Traceを経由して現行Artifactを証拠範囲として選ぶ。旧source本文は保持しないため、行単位の旧新diffは主張せず、hash差分と現行sourceのbounded rangeだけをモデルへ渡す。1 MiB超の変更Artifactが含まれる場合はASTRA provider IDだけに割り当てる。返却された引用はcurrent snapshotのbyte範囲と完全照合し、関連IDも計画に含むID集合に限定する。結果はレビュー助言であり、Trace、Review、EvidenceRunを作成せず、テスト実行や承認へ変換しない。
仕様アンカーをモデル入力へ添付するときは、原文の範囲から最大16 KiBのUTF-8接頭辞を読み、切り詰めの有無を `excerptTruncated` または `quoteTruncated` に記録する。長いアンカーも全文をメモリに読み込まず、原文の位置とハッシュを保持する。切り詰めた引用を完全な証拠として扱わない。

## RTL探索順序の補足
要求内の識別子に一致する構文シンボルと代入右辺の識別子を手掛かりに、関連範囲を先に処理する。小規模RTLの構文索引から得た右辺参照は構文上の検索ヒントで、名前解決や elaboration による接続証明は含まない。同名信号による余分な候補は生じ得る。大規模RTLの字句module索引には右辺参照がない。探索順を変えても全範囲の被覆を維持する。ヒントは内容ハッシュで保存し、欠落・破損時は再構築する。
巨大RTLでは要求内の識別子を256 KiB単位で字句検索し、一致した窓を優先する。コメントや文字列にも一致し得るため、構文上の依存や接続の証明には使用しない。検索結果は内容・検索語・窓境界に束縛してSQLiteに保存し、破損時は再検索する。
巨大RTLの一致窓を含むmoduleは最大4件、合計16 MiBまで選択構文解析する。代入の左辺・右辺と外側のif/case条件の名前から最大2段の探索ヒントを作り、内容と検索条件とpyslang版に束縛して保存する。名前解決、条件の成立、generate展開、階層間接続はこの探索で証明しない。解析不能なmoduleも元の全範囲処理に残す。
タスク実行開始時と各provider割当の呼出し直前に公開snapshotを照合する。公開版が変わった計画は実行を拒否し、未送信の割当は送信しない。既に送信した呼出しは取り消せない。ファイル変更の検出は索引更新に依存する。
字句検索は各窓で最大8種類の一致名を保持する。頻出語による処理集中を避けるため、窓内の一致検査は256件で打ち切る場合がある。探索ヒントの欠落はRTLの被覆範囲を減らさない。
## RTL 語彙探索の同時実行

同じ索引済みソース、範囲座標、検索語の探索が並行した場合、読み取りを共有する。
待機側のキャンセルは他の要求を停止しない。実行側がキャンセルされた場合、
待機中の要求は自身が有効なら再探索する。共有結果を返す前にソースの版を再確認する。
探索結果は候補の優先順位にのみ使用し、リンクの承認を意味しない。
RTL job の未処理範囲は内部では不変の範囲参照として保持し、checkpoint には task 内の位置を保存する。compact 応答では件数だけを返し、全範囲の辞書は詳細応答を要求した際に生成する。再起動時も範囲参照を復元する。
仕様要求抽出は最大 1,000,000 slice を計画上限とし、超過時は範囲サイズの増加を求める。途中経過では未処理範囲を毎回展開せず、compact 応答と `/api/v1/tasks/requirements/jobs/{jobId}/ranges` のページ取得を利用する。候補 100 件または未解決 500 件に達した場合は追加割当を停止し、未処理範囲を残す。未解決の理由はレビュー画面に表示する。
要求抽出のビューワーは `POST /api/v1/tasks/requirements/plan-jobs` で計画をバックグラウンド実行する。状態取得とキャンセルには同じ job ID を使う。計画概要は割当件数と先頭ページを返し、残りは `/api/v1/tasks/requirements/plans/{taskId}` の start、size、assignment、unprocessed で取得する。従来の同期 plan API も利用できる。
RTL計画の `providerLoads` は、プロバイダー別の割当数、範囲数、原文bytes、
共通入力を各割当に加えた文脈bytesを返す。WorkbenchでAstraと他モデルの
割当配分を実行前に確認できる。文脈bytesはJSON化後の送信サイズを表さない。

RTL分割の永続キャッシュは通常形式と分割形式を合わせて、保存時に64件、
論理ペイロード256 MiBまで保持する。古い保存から削除する。SQLiteファイルの
物理サイズには空きページや他の索引も含まれる。欠落した分割は原文から再構築する。

パタン生成はモデルの同時実行枠を待つ間もキャンセルを確認する。
未送信の割当は完了扱いにせず、再開時の処理対象に残す。送信済みの呼出しは
応答またはタイムアウトまで待つ。

検証パタン候補の計画では、適用プロファイルの義務と既存パタンを要求 ID ごとに
索引化する。同じ Core スナップショットの並行計画は索引構築を共有し、再読込時は
索引を破棄する。候補の生成や承認状態には影響しない。
合成義務・パタン各10万件の計画測定は [測定記録](../evidence/core/pattern-context-scale.json)
を参照。初回構築と再利用を分け、HTTP とモデル実行は含めない。
`python tests/pattern_context_scale.py --count 100000 --samples 30` で再測定できる。

RTL の語句検索は128語を超える場合、識別子を読み取って集合で照合する。
共通接頭辞を持つ多数の検索語による正規表現の再試行を抑える。
合成370 KB・4096語の [測定記録](../evidence/core/rtl-prefix-search-scale.txt) は
原文検索初回123 ms、キャッシュ取得19 ms、従来方式の正規表現構築と走査1433 msだった。
`python tests/benchmark_rtl_search.py --blocks 1 --prefix-words 4096` で再測定できる。
比較用の走査は境界判定を含まず、実プロジェクトの性能保証には使用しない。

複数RTLの語句探索と限定依存解析は、計画内で最大4ファイルを並行処理する。
結果は選択ファイル順に統合する。失敗時は他の探索に取消を通知する。
SV構文解析は別途共有の2件・64 MiBの受付制限に従う。
取消は構文解析の受付待機にも伝える。実行中のnative解析は終了後に結果を破棄する。

RTL計画の共有仕様アンカーは、同一計画内で一度だけ原文を読み取る。複数要求に現れる場合も各要求の文脈に含め、入力上限には出現回数分を加算する。キャッシュは計画終了時に破棄し、原文確認は `ValidationReader` の版確認に従う。

## 大規模RTL優先順位の位置索引

4,096範囲以上の優先順位付けは元の範囲列と32bit位置索引を保持する。複数ファイルの範囲列も連結ビューで扱う。順序は承認リンク、字句・構文候補、残りの順で安定する。元の範囲列自体のメモリ使用量は別途必要となる。

`python tests/benchmark_rtl_priority.py --count 100000` は既存範囲列を除いた追加メモリを比較する。単純な参照リストを使う対照との比較であり、時間には tracemalloc と優先順位判定の負荷を含む。Windows の計測では追加メモリのピークは約1.82 MBから0.64 MBへ減少した。構築時間は約156 msから511 msへ増加したため、実運用の処理時間改善は未確認である。
仕様抽出の入力窓は、上限の後半に空行がある場合に段落境界を優先し、なければ改行境界を使う。長い単一行はUTF-8文字境界で分割し、全バイトの範囲とdigestを保持する。上限を超える段落や要求全体の保持は保証しない。

## プロバイダー入力の事前サイズ検査

Responsesアダプターは範囲本文を空にしたメタデータと、各本文のJSONエスケープ後のUTF-8バイト数から入力サイズを算出する。指示文と出力スキーマを加え、上限超過時は全文プロンプトを生成せず拒否する。許可時は従来と同じ形式で送信する。非ASCII本文の検査は範囲単位で行う。境界値と大容量ASCIIの拒否は `tests/test_providers.py` で確認する。

## RTL 分割計画の共有キャッシュ

RTL 分割計画の共有キャッシュには全 byte を被覆した結果だけを保存する。部分結果は別の予算の計画に再利用しない。保存済みの完全な計画も呼び出しごとの範囲数上限を検査し、超過時は明示的に拒否する。
## 検証パタン生成の並列実行

検証パタン生成もモデル別の割当位置から空き枠へ送信する。先行モデルの応答待ちで別モデルの割当を隠さず、結果は元の割当順で保存する。再開時は完了済み位置を除外し、取消時は開始済み処理を回収する。ローカルモデルの同時実行は1件とする。
