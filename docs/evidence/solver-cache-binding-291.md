# #291 / 91 §8.5 キャッシュ境界

既存の witness 再評価、solver lane、worker停止、部分結果記録を再利用。
キャッシュ書込時に別入力のdigest/対象IDを拒否し、直接有限タスクのSAT witnessを再評価する。
正式タスクは解決済み入力digestを要求する。時間切れを確定結果として保存しない。
固定結果fixtureの静的条件解析 scope を condition_only に整合した。
時系列到達性の bounded scope は維持した。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_solver_cache_binding.py
python -B -m unittest discover -s tests/unit -p test_solver_result_cases.py
python -B -m unittest discover -s tests/unit -p test_solver_reachability.py -k Cache
```

Windows / Python 3.10、計6件成功。独立証明検査・実EDA・人による除外承認は未実施。
