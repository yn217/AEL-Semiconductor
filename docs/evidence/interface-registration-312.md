# 39章 §7.3 IP間インターフェース組合せ

## 確認済み

仕様基準 `89f94d3`、実行時 HEAD `8fe48112dedfc05db23f0aa7743b07a5577100b5`。Windows、Python 3.10.9。固定入力 S/P の valid/ready channel と仕様アンカー、義務 OB を使用。

```powershell
python -m unittest discover -s tests/unit -p test_interface_registration_candidate.py
python -m unittest discover -s tests/unit -p test_interface_contract_exploration.py
```

候補3件、既存探索28件成功。選択した候補を既存の組合せ行に展開し、既知の09義務へ明示対応した。未知義務、異版、未定義 channel 機能を区別し、検証済みとはしない。

## 残件

ローカルの登録プレビューに限定する。永続登録、実 IP 契約の独立照合、Workbench 接続、独立受入は未実施。承認や検証実行を生成しない。
