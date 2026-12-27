# EXT-158 / #276 質問・回答の版付き表示候補

既存 `QuestionLedger` と `ai-question-list.mjs` を再利用する。専用読取投影は要求単位の版履歴、対象、snapshot/profile、回答版と再評価の参照を確認し、独立コピーを返す。承認・検証証跡は生成しない。

固定 `examples/sync_fifo` の `TR-RTL-001` に対応する要求を使用した。質問、保留、回答後の再評価待ち、再評価、旧版の stale 表示を確認。壊れた版履歴と回答版参照を拒否する。永続保存、外部送信、仕様への反映は行わない。

Windows 10、Python 3.10.9、Node v24.18.0 で次を実行した。

```powershell
$env:PYTHONPATH='src;tests;.'
python -B -m unittest discover -s tests/unit -p test_ai_question_version_projection.py
python -B -m unittest discover -s tests/unit -p test_ai_qa_thread.py
node --test tests/ai_question_list.test.mjs
```

新規 3 件、既存台帳 3 件、表示テスト 1 ファイルが成功。製品接続、永続化の正本境界、権限、実ブラウザ、独立受入は未確認。採否と保存契約は親 Issue で判断する。
