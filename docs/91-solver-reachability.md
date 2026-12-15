# 91 SAT/SMT・到達性解析 v0.16

## 1. 範囲
P0。35/60/82/90を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: SolverTask, AssumptionSet, TransitionModel, Witness, ProofScope。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
bitvector式のSAT/UNSAT/UNKNOWN/TIMEOUTと遷移系の到達性を分離。初期状態、遷移、環境制約、bound、solver版を固定。4-state未対応はunknown。

## 4. 処理・異常系
条件重複はA∧B、条件穴は合法領域∧¬(A∨B...)、同値は差集合の充足性で確認。到達性は別タスク。証拠と仮定を保存し、RTL由来の到達不能で仕様義務を自動除外しない。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-91-01: 矛盾する仮定、SAT witness、bounded UNSAT、timeoutを区別。
- SYS-91-02: 異snapshot/profileの混用を拒否。
- SYS-91-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-91-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
