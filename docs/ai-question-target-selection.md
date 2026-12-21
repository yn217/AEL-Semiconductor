# AI 質問の関連付け選択

AI 判断パネルは要求に直接紐づく実装・検証 Trace を選択して、ローカル質問 JSON を作成します。選択と内容のプレビュー後に利用者が保存します。外部モデルへの送信は行いません。

Workbench 内部の読み取り API `GET /api/browse/{snapshot}/question-targets/{requirement}?start=0` は最大20件の `items` と次の `start` を示す `next` を返します。終端は null です。各項目に Trace ID、関係、接続先、レビュー状態を含めます。現行プロファイルの有効な proposed / approved の `implemented_by` と `verified_by` が対象です。

質問には選択した Trace の登録済み原文アンカーと、検証パタンへの直接リンクがある場合はそのパタンを含めます。パタンの出所と Trace のレビュー状態を保持します。パタン本文は1質問あたり64 KiBまでです。回答の引用は登録アンカーと完全一致する必要があり、候補の追加によってリンク承認や検証実行は発生しません。

対象試験は `python -m unittest discover -s tests -p test_ai_answer_preview.py` と `python tests/browser_ai_question_targets.py` です。
