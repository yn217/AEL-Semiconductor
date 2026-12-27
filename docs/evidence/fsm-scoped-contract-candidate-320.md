# 41章 §9.1 FSM 候補の適用範囲検査

仕様基準 `89f94d3`、実行時 HEAD `f56b19ab9816b19879066db71ffea3185e0a49bc`。Windows、Python 3.10.9。既存の仮 FSM、状態、遷移を使用した。

```powershell
python -m unittest discover -s tests/unit -p test_fsm_scoped_contract_candidate.py
python -m unittest discover -s tests/unit -p test_fsm_contract_model.py
```

候補5件、既存17件成功。全レコードが同じ古い版でも要求版と不一致なら要約を返さない。profile、instance の不一致、priority と reset の原文 anchor 未解決、既存スキーマと符号重複の診断を確認した。catalog 未提供時は未確認の ID を返す。

既存の §9.1 候補スキーマと参照検査を使用する。正式契約変更、原文 anchor の実データ供給、Viewer/API 接続、独立受入は未実施。承認や検証実行の証跡は生成しない。
