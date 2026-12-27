# 42章 §9.1 メモリ候補の適用範囲と原文参照

仕様基準 `89f94d3`、実行時 HEAD `f56b19ab9816b19879066db71ffea3185e0a49bc`。Windows、Python 3.10.9。既存の仮 Memory、MemoryPort、CollisionRule を使用した。

```powershell
python -m unittest discover -s tests/unit -p test_memory_scoped_contract_candidate.py
python -m unittest discover -s tests/unit -p test_memory_contract_model.py
python -m unittest discover -s tests/unit -p test_memory_profile_references.py
```

専用4件、既存14件と2件成功。候補スキーマと既存の参照検査を使用し、要求 snapshot/profile/instance と原文 anchor を照合した。版・profile・instance 不一致、未解決 anchor、不正な readResult、bank 分割、write 優先不足で部分グラフを返さない。unknown と null は補完せず、catalog 未提供時は未確認 ID を返す。

正式契約変更、実データの anchor catalog 供給、Viewer/API 接続、独立受入は未実施。承認状態は生成しない。
