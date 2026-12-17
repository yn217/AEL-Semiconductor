# STR-07 仕様・RTL関連付け精度評価契約（候補）
[STR-01](spec-rtl-semantic-trace-contract.md)〜[STR-06](spec-rtl-change-tracking-impact-contract.md)を評価する。構造関連、意味整合、仕様不足、変更追従を別評価。実行検証の代替ではない。
## 1 評価集合
既存examplesの同期FIFO、非同期FIFO、AXI write arbiter、L2 MSHR、NoC creditを候補にし、実ファイルと版を確認してから採用。Register Bank、DMA、AI MAC/quantization、Clock Controller、Interrupt Controllerを追加候補とする。各IPに仕様原文、RTL、profile、独立gold、負例、変更版を用意。合成fixtureと実設計由来を区別し、公開許諾を確認。実在未確認のfixtureを完成扱いしない。
## 2 Gold
GoldCase={caseId,fixtureId,snapshotDigest,profileId,requirementId,atomId,sourceSpans,requiredRoles,alternatives,negativeFragments,semanticVerdict,gapRefs,reviewRefs}。alternativesはOR集合、各alternativeは必須roleごとのAND span集合。spanはartifact/byteStart/byteEnd/digest/scope/kind。正解は探索器出力を見ずに設計者2名が独立作成、相違を第三者または合議で解決、未解決はambiguousとして別集計。原文不足はunknown/gap、RTLから補完しない。gold版を固定してから評価。
## 3 分割
IP family単位でdevelopment/calibration/holdoutを分離。同一RTLのrename/mutation/派生profileを別splitに漏らさない。holdoutのgoldをAI質問・辞書・ranking調整に投入禁止。評価後の変更は新benchmark版。AIの事前学習混入は完全に排除できないため制約を記録。
## 4 span一致
厳密一致を主指標、補助に同一scope/kindでbyte IoU>=0.8（暫定）。広いalways/module全体で細粒度式を代替しない。必須role、profile、artifact、scopeが一致しなければ誤り。重複候補は最初のみ正解寄与、後続は重複として記録。複数代替のうち完全な一集合を取得すればbundle成功。別代替の断片混合で成功にしない。
## 5 指標
Recall@K=取得したgold断片数/対象gold断片数（代替ごと算出し最大値、代替混合禁止）、Precision@K=正解候補数/実返却候補数、MRR=最初の正解順位逆数の平均（なし0）、CompleteBundle@K=必須集合取得case率、WrongScopeRate=誤scope/profile候補数/全返却候補数。K=1,5,10,20。空分母はN/A、件数を併記。IP別macroと全case microを区別。意味判断はrelated/partial/unrelated/conflict/unknownの混同行列、gapはprecision/recall、unknown率を報告。未解析・打切り・errorを別計数し黙って除外しない。未確定goldのみ主指標除外、件数明示。
## 6 変更・負例
同名別module、要求/受理混同、full/almost_full、逆極性、幅符号、reset優先、追加guard、Latency、profile/generate、macro、複数span欠落、無関係な高類似コード。変更版はコメント移動、rename、分割統合、削除、意味変更。関連付けの誤維持率、再探索成功率、影響漏れ率を独立goldで測る。mutationが構文妥当か独立確認、無効mutationは別分類。
## 7 比較実験
Aタグ/文字列、B辞書追加、C AST、D依存/階層、E ranking、F AI追加のablation。固定入力、同一予算、同一gold、同一Kで比較。AIはサービス/モデル表示/取得日時/質問digest/回答digest/回数を記録、再現不能条件を明示。手動subscription AIを許容しAPI必須にしない。AIなしをbaseline。AI出力の架空span、誤引用、unknownを計測。
## 8 暫定目標
holdoutでRecall@10>=0.90、CompleteBundle@20>=0.80、WrongScopeRate<=0.02、意味変更の誤自動承認維持0件、架空spanの承認0件。初期目標で正式合格基準ではない。IP別結果、件数、信頼区間（caseの独立性に注意しIP単位bootstrap候補）を提示。速度は既存03のUI目標と別にcold/warm検索p50/p95、index時間、peak memory、OS/CPU/RAM、候補数を記録。閾値未達を隠さない。
## 9 成果物
benchmark manifest、gold JSON、negative/mutation manifest、runner argv、input SHA256、raw results、metrics、error cases、review記録を保存。結果はrunId/snapshot/profile/index/algorithm/dictionary/gold digestに紐付ける。未実行を0点やPASSにしない。GUIは関連候補dockから根拠/誤関連/未取得roleへ移動、評価結果は開発用画面に分離。
## 10 受入候補
STR7-01 gold独立性、02 span厳密、03 IoU、04 scope、05 profile、06 重複、07 OR代替、08 AND必須、09 混合集合拒否、10 空分母、11 K、12 MRR、13 macro/micro、14 unknown、15 打切り、16 split漏洩、17 mutation妥当性、18 rename、19 意味変更、20 影響漏れ、21 ablation、22 AI架空引用、23 再現manifest、24 性能、25 未実行表示、26 gold版変更。固定fixture・gold・runner・試験未済。正式schema/API/DDL未変更。
