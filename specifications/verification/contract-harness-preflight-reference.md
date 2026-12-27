# v0.99g ハーネス参照実装・事前検査（候補）

[v0.99f](contract-test-harness-ci-contract.md)の最初の実装単位。読み取り専用preflightを追加する。実行worker、独立oracle、CI、正式受入は未実装。

## 入出力
- [実行計画](../../tests/readiness/contract-runner-plan-v099f.json)と基準commitの隔離checkoutを入力とする。Python 3.9以上候補。Git blob SHA-1は基準との一致検査用であり、証跡の真正性や認可を保証しない。
- [参照コード](../../tests/readiness/run_contract_preflight.py)はrunnerと直接入力のbytesを照合し、欠落・不一致・root外参照・重複runnerを報告する。直接入力一致でもexecutionStatus=not_run、productAcceptance=false。
- 終了コード0は直接入力検査成功のみ。1は検査エラー。JSON不正や予期しない例外は起動異常として上位が記録する。
- 実行例（基準checkoutと計画ファイルを別途準備）: `python tests/readiness/run_contract_preflight.py --root BASELINE_CHECKOUT --plan tests/readiness/contract-runner-plan-v099f.json`。
- CRLF自動変換でblobが変化する場合も拒否する。隔離checkoutの改行変換を無効化して再確認。元ファイルを自動修正しない。

## 段階的な実行仕様
1. 計画形式・非空集合・基準commit・全runner集合を独立検査。今回の参照コードは信頼済み計画を前提とし、これらの完全検査は未実装。
2. 直接入力照合。symlink/junction、TOCTOU、実行時の動的読取、間接依存、外部packageを別検査。今回のpath検査は隔離の代替ではない。
3. 実行許可を別操作として確定。閉包未確認は調査専用。OSごとに環境manifestを固定し、Python -O禁止、子process停止と出力上限を検査。
4. attempt単位で生ログ・終了理由・実測値を保存。既存legacy runnerのexit 0を個別受入PASSへ昇格しない。
5. 独立oracle比較、証跡検査、公開CASを別コンポーネントとする。G0〜G7の判定は変更しない。

## 対照試験
[単体試験](../../tests/readiness/test_contract_preflight.py)に空blob既知値、正常一致、未実行保持、変更、欠落、重複、root外参照を登録。実行コマンド: `python tests/readiness/test_contract_preflight.py`。今回未実行。Windows/Linux、実checkout、20 runner実行、正式CIは未確認。

## 残作業
計画schema・完全性検査、間接依存閉包、隔離実行と停止制御、ログmanifest、case単位oracle、要求対応漏れ検査。既存正式Schema/API/DDL・REM状態・UIは非変更。次工程は参照試験実行と要求/受入/テスト対応台帳の照合。
