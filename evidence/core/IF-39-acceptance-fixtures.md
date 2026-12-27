# 39章 §6・§7.5 / #314 受入候補試験

仕様の IF-AT-01〜08 と IF-D01〜05 に基づく隔離した合成入力を追加した。期待値は仕様の規則から直接記述し、実装出力を記録して期待値に転用していない。既存の `hardware-domain-detail-part1.json` は変更していない。

Core の正常・故障対に加え、IF-AT-07 は代替 DOM で両端の仕様・RTL・SVA 選択 callback と欠落・旧版時の無効化を確認した。実ブラウザで原文に到達する操作は未確認。skip/xfail は使用していない。

基準 `main@89f94d3`、実行時 HEAD `8fe48112dedfc05db23f0aa7743b07a5577100b5`。Windows 10 (10.0.19045)、Python 3.10.9、Node v24.18.0。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_interface_contract_acceptance_candidate.py
node --test tests/interface-contract-acceptance-navigation.test.mjs
```

Core 13 件、表示 callback 2 件成功。実データ・ブラウザ操作・独立受入の確認は残る。受入承認を生成していない。
