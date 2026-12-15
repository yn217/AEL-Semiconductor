# 92 RTL Elaborated Design解析 v0.16

## 1. 範囲
P0。13/44/75/89を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: CompileProfile, ElaboratedInstance, NetBinding, GenerateScope。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
filelist、include、define、top、parameter override、generate、interface/modport、bind、packageを版固定。slang等のadapter候補を実測で選定。未対応構文を隠さない。

## 4. 処理・異常系
構文索引→elaboration→instance別symbol/port接続→driver/load→原文span。部分成功は範囲明示。実行時UVM階層は別証跡。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-92-01: generate配列、異幅instance、未解決module、複数driver、マクロ原文を確認。
- SYS-92-02: 異snapshot/profileの混用を拒否。
- SYS-92-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-92-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。
