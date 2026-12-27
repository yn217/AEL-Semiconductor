# EXT-152 / #269 EDA互換性の採用前確認

Windows / Python 3.10。固定CSV・SARIFを既存分類器とCSVパーサで検査。
原本SHA-256、ツール版、形式版、snapshot/profile/compile/conditions の比較を保持する。
CSVの宣言メタデータは入力側の主張であり、実ツールの認証は行わない。
異なる条件を比較可能とせず、不明な条件は unknown とする。外部EDA実行なし。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_eda_compatibility_probe.py
```

2件成功。正常CSV/SARIF、形式不正、原本digest不一致、SARIF製品版不一致、
条件差異を確認。測定値の意味、実ベンダー出力、独立受入は未確認。
候補は読み取り専用。正式な対応版、採用段階、権限は #107 で決定する。
