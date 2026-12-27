# 42章 §9.4 メモリ比較の入力経路

仕様基準 `89f94d3`、実行時 HEAD `f56b19ab9816b19879066db71ffea3185e0a49bc`。Windows、Python 3.10.9。

```powershell
python -m unittest discover -s tests/unit -p test_memory_comparison_cases.py
python -m unittest discover -s tests/unit -p test_memory_contract_api.py
```

専用3件、既存 API 10件成功。隔離したローカル JSON のケースを、現在の snapshot/profile、信頼できるレビューの内容 digest、原文 anchor と照合する。承認済みケースだけを既存 Core 比較形式に変換する。版違い、未承認、変更済み、anchor 未解決、非正規 address、プロジェクト外のパスを拒否する。

接続箇所は `sael.source.memory_comparison_cases.load_reviewed_memory_cases`。モデル公開時に信頼できるレビューと解決済み anchor を渡し、戻り値を `model.memory_contract_cases` に設定する。レビュー供給元とモデル公開時の接続は未実装。RTL/macro の自動抽出、実ブラウザ独立受入、正式 API 契約変更は未実施。既存 Viewer は変更していない。
