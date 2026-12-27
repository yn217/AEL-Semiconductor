# 47章 §9.2 電源遷移の部分順序解析

仕様基準 `89f94d3`、実行時 HEAD `b233fe713089629de1404b93c841e9ed5bd20cd4`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_power_sequence_records.py
python -m unittest discover -s tests/unit -p test_power_contract.py
```

専用3件成功。既存23件中22件成功、1件は既存試験が `tests/viewer/styles/style.css` を参照して `FileNotFoundError`。実ファイルはプロジェクト直下の `viewer/styles/style.css` にある。共有試験は変更していない。

採用レビューの対象 digest、現行版、原文 anchor を照合し、明示された step の前後関係と役割だけを既存解析へ渡す。循環を conflict、役割・採用根拠不足を unknown とする。in-flight 期待を個別に扱い、UPF と実測を別の証跡として返す。

接続箇所は `sael.core.power_sequence_records.analyze_power_transition`。採用レビュー、役割対応、実測データの実供給、Viewer 接続と独立受入は未実施。
