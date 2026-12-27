# 91章 §8.2 / #288 リクエスト・結果候補

既存 `solver_reachability` のタスク検査と結果を再利用する。専用 `solver_result_contract_review.py` は表示前に ID・版・scope・仮定状態・時刻付き witness を確認し、独立証明検査済みや実行証跡として扱わない。

固定 `tests/contracts/solver-result-cases.json` の v0.1 を使用。SAT、到達、非到達、時間制限、未対応と、版違い・無界主張・重複/範囲外 witness・不明な仮定の異常対照を確認した。Windows 10 (10.0.19045)、Python 3.10.9。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_solver_result_contract_review.py
python -B -m unittest discover -s tests/unit -p test_solver_result_cases.py
```

新規 3 件成功。既存 `test_solver_result_cases.py` は失敗。固定 fixture の静的 gap 2 件は scope `bounded` を期待するが、既存実装は `condition_only` を返す。結果の SAT/timeout 自体は一致する。共有 fixture と実装のどちらを更新するかは契約レビューに残す。正式 schema、SMT 製品選定、独立受入は未確定。
