# EXT-142 却下・保留・再提案

#259 の読み取り専用プレビュー。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存の設計判断検査と review rejection ledger を再利用する。
旧版の却下・保留理由、対象版、digest を保持し、同文再提示と
変更根拠付きの再提案候補を区別する。変更内容の意味同値は証明しない。

```sh
python -B -m unittest discover -s tests/unit -p test_design_reproposal_preview.py -v
python -B -m unittest discover -s tests/unit -p test_reviews.py -k test_reject_defer_reproposal_keep_history_and_stay_distinct -v
```

新規4件、既存1件成功。元の理由、版、同文、根拠不足、異scope、履歴重複、
既存 review ledger を固定対照で確認。元履歴を変更せず、新規承認も行わない。
実ブラウザ・独立受入は未実施。既存保存経路は rejected を
reproposalOf の対象とし、deferred の再提案保存拡張は未実施。
共有 UI/API、正式 schema、正本は変更していない。
