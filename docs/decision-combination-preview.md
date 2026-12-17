# 決定表・動作組合せの候補評価

リモートの DEV-019/020 候補契約を参照し、既存の正本スキーマから独立した評価器を追加した。正式統合とレビューは未完了。

- `decision_table.py` は軸の直積を全件生成せず、ordinalから最大100行を取得する。IDは表・profile・軸選択から導出する。候補規則と外部で有効性を確認した規則IDを区別し、既定では何も承認しない。競合、根拠付き優先順位、未判定を分ける。
- `interaction_cases.py` は操作phase、domain、同edgeと前後の差、区間端、資源同一性の矛盾を検査する。動作意味や実行結果の証明は行わない。
- 適用性、到達性、刺激合法性は未判定のまま保持する。domain制約評価、正式なReview/Assessmentとdigestの統合、UIと保存APIは残る。
- `tests/fixtures/fifo-decision-reference.json` は origin/main の `tests/contracts/fifo-decision-oracle.json`（b40cecc）を独立参照用に複製した。独立レビュー済みの証跡ではない。

対象試験は `python -m unittest discover -s tests -p test_decision_table.py` と `python -m unittest discover -s tests -p test_interaction_cases.py`。
