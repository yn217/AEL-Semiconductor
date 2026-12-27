# 暗黙仕様・曖昧性検出契約 v0.44（EXT-105/107候補）
## 1. 範囲
35/36/80/83とv0.31のSourceUnit/TargetKeyを再利用。新しい独立Gap正本を作らない。M2手動、M3有限決定論、M4独立AI反証。仕様の不存在を無条件に証明しない。
## 2. 探索対象
GapProbe {targetKey,scopeDigest,caseRef,observableRef,phase,viewpoint,requiredSourceRefs,assumptionRefs}。観点は受付、更新、保持、副作用、優先、reset/error、資源同一性、時間、環境、構成、valid条件。各caseの観測対象ごとに義務を発行。動作が存在しても全出力の期待が定義済みとは限らない。
## 3. 根拠探索
直接要求→表→一般規則→参照先→承認済み設計契約の順に検索するが順序は優先規則ではない。否定・例外・適用profileも取得。根拠集合と未取得資料、検索版、導出手順を保存。一般規則で一意に導出可能なら欠落ではない。RTL、テスト、AI推測は別由来で仕様根拠にしない。設計理由と規範要求を区別。
## 4. 判定
各case/observableに適用可能な承認済み規則を収集。資料不足・型不明・適用未決・solver timeoutはincomplete_search。明示優先は根拠がある場合だけ適用。全域で期待一意ならdefined_direct/defined_derived。適用可能な期待が複数あり両立不能ならconflict_candidate。異なる合理的解釈で結果が異なるならambiguous。全資料確認済みで期待根拠なしならmissing_candidate（人が確認するまで未定義確定禁止）。同一期待の重複は矛盾でない。適用性、合法性、到達性は別軸。禁止刺激の拒否義務を消さない。
## 5. 決定論的探索
有限partition Cと規則guard G_iについて C AND NOT(OR G_i) の充足例を穴候補、C AND G_i AND G_j AND incompatible(E_i,E_j) を矛盾候補とする。先にCの整合性確認。期待は同一observable/phase/typeで比較、複数制約は同時充足可能性を検査し単なる文字列差で矛盾としない。一般規則を含む。優先適用後の有効guardを使用。SATはモデル内witness、到達性は別。UNKNOWNは未判定。無限領域の代表値は証明ではない。
## 6. 独立解釈
A/Bは同一原文とscopeを独立取得、互いの結論を非公開。InterpretationCandidate {sourceRefs,assumptions,condition,expected,derivation,unresolvedRefs}。両案の期待差が生じる最小条件を候補化。統合は和集合、片側のみの指摘を保持。人の決定で既存GapRecord/Review/DesignDecisionへ接続。AIは優先順位や仕様を確定しない。
## 7. MSHR例
REQ-MSHR-003/006: 同一WAIT_REFILLへのmergeとrefill同edge、空きありなら新waiterもRESPOND listに含む。006の明示規則がある正常版は欠落誤報禁止。006の当該文だけを除く変異版は、003/005の一般規則から同時更新の結果が一意に導出できるか再確認し、直ちに欠落断定しない。最後responseと新規requestは002のpre FREE規則でも再利用禁止を導出可能。resetと他動作の受付優先は007の状態初期化と区別して根拠を確認する候補。環境の協調廃棄を設計内部の受付抑止と同一視しない。
## 8. 証跡とUI
FindingCandidateにprobeRef、classification、sourceAnchorRefs、missingUnits、witness、alternativeInterpretations、derivation、scopeDigestを保持。既存80/36のAPI・queue・CASを再利用。左右比較で原文と期待候補、条件表の未定義セル、反例時点、未取得資料、一般規則の導出を表示。修正案は別proposal、承認後再探索。旧結果stale。正式schema/API追加は未確定。
## 9. 受入
正常対照と欠落・矛盾変異を対で評価。候補検出率と誤報率、未判定率を別集計。独立gold未承認の結果を品質保証に使わない。全対象の列挙/評価/レビューを別管理。実装・solver・AI実行未済。
