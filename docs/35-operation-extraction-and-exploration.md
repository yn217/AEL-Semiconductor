# 35 動作抽出・組合せ探索エンジン v0.10

## 1. 目的と段階
14/24/33/34を具体化する。AIは動作・条件・根拠の候補抽出を担当し、探索対象の列挙、進捗、重複、終了判定はCoreが管理する。生成件数やAIの「これ以上ない」という回答を終了条件にしない。M2は手動登録と有限表の列挙、M3は型付き条件と有界探索、M4はAI抽出と独立反証。未知の要求を含めた完全性は保証しない。

## 2. 入力の棚卸し
snapshot/profileごとに仕様の章、段落、表セル、図注、脚注、参照先をSourceUnitとして索引化。原文spanとdigestを保持。各unitに未処理/候補抽出済/情報のみ/対象外候補/要確認を付与。章を飛ばさない。参照先未取得、画像未解析、曖昧な代名詞、表結合セルは診断し未処理を残す。
抽出観点: 動作主体、対象資源、発生条件、受付、開始、終了、中断、状態更新、出力、保持、禁止、例外、時間、環境仮定、構成。否定文も対象。複数章にまたがる規則は根拠を複数保持。RTLから得た候補は別の実装由来タグを付け、仕様の正本へ昇格しない。

## 3. Operationカタログ
OperationDefinitionは34を使用。別名、上位/下位動作、発生phase、読み書き資源、排他グループ、transaction identity、clock/reset domainを補助情報として提案する。抽象動作と下位phaseを重複した義務にしない。例: FIFO Write requestとWrite acceptは同じOperationの異phase、拒否は期待結果。MSHR allocationとmergeは別動作。抽出担当と独立レビュー担当が原文から候補を照合し、片方にしかない候補を消さない。
全unit処理済みと全Operation発見済みは別。未承認カタログは暫定分母と表示。

## 4. 探索空間の契約
ExplorationPlan = {id,snapshotId,profileId,catalogDigest,partitionDigest,ruleDigest,relationKinds,maxArity,maxEdges,maxInFlight,resourceClasses,phaseSelections,delayPartitions,assumptions,limits,version}
maxArityは同時または関係するoccurrence数。maxEdgesは局所domainの有界範囲。異domainは別の時間モデル。初期状態集合と環境制約も版固定。制約不明は勝手に除外しない。
同時ペアは対角込み n(n+1)/2、方向付きペアは n²（各Operationを1種としてphase等をまだ展開しない場合）。例 n=10なら55/100。実際のケース数はphase、資源、条件、時間窓で増える。対角は別transaction等の識別を必要とする。同時三つ組は重複を許す多重集合として n(n+1)(n+2)/6。全三つ組を実行可能と主張しない。
canonical keyはOperation/phase/instance/transactionの関係、時間制約、初期条件、profileの正規化表現。対称関係のみ順序を正規化。方向付き順序や同一資源/異資源は統合禁止。snapshotは評価版として別保持し、同一意味のIDを改版で追跡。

## 5. 列挙アルゴリズム
1. カタログの全対象と条件分割を固定し、未承認項目を表示。
2. 全ペア骨格を生成。各骨格をphase、resource relation、時間関係、条件で展開。遅延は0/1/境界前後/範囲内/範囲外など仕様に基づく。無限範囲を有限代表で証明済みにしない。
3. 各骨格の展開cursorと未展開範囲を永続化。大規模直積は遅延生成。正確な総数が未計算ならunknownとする。
4. 3動作以上は共有資源への同時更新、優先規則、reset/error介入、仕様で要求された組合せを優先。未選択の高次領域も探索範囲外として残す。優先順位は実行順であり除外条件ではない。
5. 適用性、環境合法性、到達性、期待定義を別軸で評価。禁止刺激が入力可能なら拒否/エラー義務を生成。環境違反と設計違反を分ける。
6. 各期待の根拠を照合し、未定義候補、矛盾、計画不足を出す。既存義務との意味重複はレビュー対象。
7. 反証担当が条件の逆転、境界、優先規則、保持、副作用、複数transaction、resetを独立確認。
8. 新Operation/partition発見時は新plan版を作り差分を列挙。旧版の完了状態を引き継がない。

## 6. 条件・到達性の解析
M2では手動判定と明示根拠。M3では型付き式の有限評価、SAT/SMT、状態探索adapterを段階導入。bit width、signedness、overflow、4-state、pre/post、reset、domainの意味を明示。未対応式はunknown。自然言語を無断でsolver式に変換しない。
SATはモデル内での充足例、UNSATは指定モデル/仮定/範囲内の矛盾、UNKNOWN/TIMEOUTは未判定。到達性は初期状態と遷移関係が必要。単なる条件式のSATを実回路到達性と混同しない。RTLからの到達不能証明を仕様上の許容動作の除外に自動使用しない。bounded UNSATは非有界証明ではない。
結果にはsolver/version、入力digest、仮定、bound、witness/証明参照、実行状態を保持。反例は説明用波形へ変換可能だが実シミュレーション波形と区別。

## 7. 永続キューと再開
WorkItem = {id,planId,kind,targetKey,inputDigest,status,attempts,leaseUntil,dependencies,outputRefs,diagnostics}
kind: extract_unit, review_operation, expand_pair, expand_higher_order, classify_case, resolve_expectation, map_obligation, counter_review。
status: queued/running/proposed/needs_review/blocked/failed/canceled/stale/reviewed。lease期限切れは再取得可能。出力とcursorは原子的に保存。冪等キーで再実行時の重複を防ぐ。失敗した項目は消さない。依存しない項目を継続。AIの出力上限、token予算、時間上限で中断した場合は残数と未展開cursorを保持。
完了判定を3段階に分離: 列挙完了（指定範囲のcursor消化）、評価完了（全対象に有効な評価結果）、レビュー完了（必要承認済み）。blocked/failed/unknownは処理記録があっても評価・レビュー完了に含めない。予算終了はpartial。空キューだけでは完了としない。

## 8. Workbench
34のマトリクスに探索範囲、カタログ版、最大arity、edge上限、未展開、未判定、候補、承認済みの件数を表示。分母がunknownの場合は率を出さない。セルから条件展開の内訳へ移動。探索範囲変更は差分プレビュー。停止/再開/再評価は明示操作。通常の左右比較を妨げない。
仕様根拠がない期待は「根拠未確認」とし、設計者確認後に「仕様未定義」。仕様の一般規則から導出できる場合は導出過程と原文を表示。実装に合わせて期待を補完しない。

## 9. 受入
EXP-AT-01: 10 Operationの骨格55/100、三つ組220を独立oracleと比較。
EXP-AT-02: 50件超のキューでAIが途中終了しても未処理が残る。
EXP-AT-03: 同時対称のみ統合し順序逆転・異transaction・異資源を保持。
EXP-AT-04: 途中停止/再起動/lease切れでcursor欠落・二重登録なし。
EXP-AT-05: 仕様変更で新plan版、旧結果stale、差分再評価。
EXP-AT-06: SAT/UNSAT/UNKNOWN/TIMEOUT、boundedとunboundedを区別（M3）。
EXP-AT-07: 仕様の一部を未取得にしたfixtureで全抽出完了としない。
EXP-AT-08: 3動作以上の未探索領域を隠さない。
EXP-AT-09: RTL由来期待を仕様根拠として承認しない。
EXP-AT-10: 予算切れ、blocked、failedでも独立タスク継続、完了偽装なし。

## 10. M2有限列挙・永続化詳細（v0.18）
Planはid,revision,snapshotId,profileId,inputDigest,orderedAxes,relationKinds,maxArity,maxCasesを固定。maxCasesは実行予算であり探索分母ではない。M2は手動承認済みカタログとpartitionの有限列挙のみ。自動phase/時間/資源の意味探索はM3。
CursorはplanId,revision,nextOrdinal（10進文字列の非負整数）, exhausted。直積のordinalを混合基数で各軸のindexへ変換する。積は任意精度整数で計算しJSON numberの精度に依存しない。空カタログは0件、完了率はnull。各ページは最大200件（提案値）、UIは最大100件を初期要求。ページの保存とcursor更新は同一DB transaction。unique(planId,revision,targetKey)で冪等化。失敗時rollbackし同じcursorから再開。
WorkItem遷移: queued→running→proposed/needs_review/blocked/failed/canceled。proposed/needs_review→reviewed（人の承認）、blocked/failed/canceled→queued（明示再試行）、任意状態→stale（入力版変更）。lease切れrunning→queued。lease tokenが一致しないworkerのcommitを拒否。試行数は取得時加算。M2は単一workerでも同じ契約を使用。AI実行はM4。
停止時にtotalKnown,total,enumerated,evaluated,reviewed,blocked,failed,unknown,remaining,cursorを保存。列挙完了はexhaustedかつ全target登録。評価完了は全対象に有効判定（unknown/failedを除く）。レビュー完了は必要承認済み。各分母を別表示。予算上限はpartial。
EXP-D01 10動作の同時55、方向100、三つ組220。EXP-D02 120対象の50件で停止し70件残る。EXP-D03 保存途中の障害でcursor進行なし。EXP-D04 同一target再登録なし。EXP-D05 2^54件の分母精度を維持し一括展開しない。EXP-D06 版変更で旧cursor拒否。EXP-D07 lease切れworkerの遅延commit拒否。

## v0.26 追加型の統一候補
[組合せ検証機械可読データ契約](combination-record-contract.md) と candidate schema を参照。旧フィールド列挙は設計経緯として保持し、候補実装では新契約を使用する。既存正本schema v1への正式統合は未完了。

## v0.32 条件分割・高次探索
[詳細契約](condition-partition-exploration-contract.md)。整数区間、骨格、transaction同一性、枝刈り、FIFO例を追加。参照計算10ベクタ照合成功、Node runner全体・意味試験26件は未実行。正式統合未済。
# 手動カタログの骨格列挙 CLI

`sael combination-explore` は `combination-check` と同じ形式のローカル JSON の
`catalog` を読み、現在の snapshot/profile に対して参照を検証する。
候補は承認済み仕様として扱わない。例として、対象プロジェクトに有効な
`analysis/catalog.json` がある場合は次のように実行する。

```text
python sael.py --project PROJECT --format json combination-explore --input analysis/catalog.json --kind simultaneous_pair --all-operations --size 100
```

`--operation ID` を繰り返すと対象を限定できる。次ページは応答の
`data.cursor` を JSON として `--cursor` に渡す。カタログ、選択、関係種別、
snapshot、profile が変わった cursor は拒否する。
未選択動作は `unselectedOperations` に残る。出力は骨格のみで、phase、資源、
時間条件の展開、到達性評価、承認、検証実行は行わない。

`--run-id RUN-001` を指定すると、候補キューを使って1ページを登録する。
同じ引数で再実行すると保存済み cursor から続行する。
状態は `.sael-workbench/operation-exploration.sqlite` に保存する。
ページと cursor は同一トランザクションで更新する。中断時は同じ位置から再開できる。
応答を失う可能性がある場合は `--at-ordinal 0` のように開始位置を指定し、再送時も同じ位置と `--size` を使う。登録済みの範囲は再取得し、未登録の途中範囲は拒否する。次ページには応答の `progress.enumerated` を指定する。
snapshot または profile が変わった場合は旧 run を stale にして、新しい run ID を要求する。
これは候補 DDL を使う明示的な試行経路であり、登録状態は queued のまま保持する。
評価・承認の完了を意味しない。`--run-id` と `--cursor` は併用できない。

保存済みの対象は同じカタログと引数に `--run-id RUN-001 --inspect` を指定して確認する。
`--start 100 --size 50` で登録済み範囲をページ表示できる。
応答の `next` が次の開始位置を示す。確認時はキューを読み取り専用で開き、
登録 cursor を進めない。版やカタログが一致しない場合は表示を拒否する。


### 正規決定表の列挙を再開する

`decision-enumerate --table DT-ID --run-id RUN-ID --cursor 0 --size 50` は
指定位置の登録または登録済みページの再取得を行う。応答の `page.next` を次の cursor に使う。
同じ run の予算は初回の `--budget` で固定できる。停止と再開には
`--pause`、`--resume` を使い、その後 cursor から登録を続ける。
`--inspect` は保存済み範囲を読み取り、`--inspect --compare-current` は現行版との差を表示する。
列挙は検証実行や承認を行わない。版が変わった run は新しい ID で開始する。
