# 90 式評価・条件解析エンジン v0.16

## 1. 範囲
P0。12/33/35/41を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: TypedExpr, EvalContext, EvalResult, Partition。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
リテラル、論理、比較、算術、bitwise、slice、concat、条件演算を段階対応。SVの幅・符号・X/Zと仕様言語の意味を混同しない。pre/sample/post、domainを明示。

## 4. 処理・異常系
型付け→対応演算検査→評価→根拠保存。4-state値と解析unknownを別型にする。自然言語は承認済み式への変換が必要。条件分割は境界・重複・穴を保持。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-90-01: 8bit unsigned 255+1を8bit結果と拡張結果で区別。X比較、signed比較、幅不明を独立試験。
- SYS-90-02: 異snapshot/profileの混用を拒否。
- SYS-90-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-90-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
