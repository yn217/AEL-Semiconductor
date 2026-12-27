# #283 / 90 §8.3 処理順

既存 expression_engine の評価に任意の stage_log を追加した。
全ASTの型・対応演算検査が成功するまで評価を呼ばない。
scope解決用の名前収集は先行し、依存一覧の公開は型検査後に行う。
字句・構文解析および型・演算検査は既存実装の内部で一体実行する。

Windows / Python 3.10。固定式で順序、未解決scope、非対応言語、
短絡される不正型、コード風入力、Bits幅超過を確認。

```powershell
$env:PYTHONPATH='src;.'
python -B -m unittest discover -s tests/unit -p test_expression_pipeline.py
```

3件成功。暫定上限は既存エンジンの128深度、10000ノード、4096幅。
正式schema・自然言語変換・RTL評価は変更していない。独立受入は未実施。
