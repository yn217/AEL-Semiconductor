# AI 質問の関連付け選択

AI 判断パネルは要求に直接紐づく実装・検証 Trace を選択して、ローカル質問 JSON を作成します。選択と内容のプレビュー後に利用者が保存します。外部モデルへの送信は行いません。

Workbench 内部の読み取り API `GET /api/browse/{snapshot}/question-targets/{requirement}?start=0` は最大20件の `items` と次の `start` を示す `next` を返します。終端は null です。各項目に Trace ID、関係、接続先、レビュー状態を含めます。現行プロファイルの有効な proposed / approved の `implemented_by` と `verified_by` が対象です。

質問には選択した Trace の登録済み原文アンカーと、検証パタンへの直接リンクがある場合はそのパタンを含めます。パタンの出所と Trace のレビュー状態を保持します。パタン本文は1質問あたり64 KiBまでです。回答の引用は登録アンカーと完全一致する必要があり、候補の追加によってリンク承認や検証実行は発生しません。

選択した `verified_by` がパタンを指す場合、`parent` にその Trace ID を指定して関連する `realized_by` と `observed_by` を取得できます。関連テスト・SVAを個別に選択すると、その Trace ID と原文アンカーを質問に含めます。親を解除すると子の選択も解除します。サーバーは回答検査時にも親子関係、版、プロファイル、レビュー状態を照合します。親子を合わせて最大20 Trace を選択できます。

質問の原文は最大40の一意アンカー、参照処理は最大4096件です。未解決、原文欠損、範囲取得不可のアンカーは `unavailableAnchors` に理由付きで記録し、画面に件数を通知します。上限を超えた場合は質問作成を拒否します。

対象試験は `python -m unittest discover -s tests -p test_ai_answer_preview.py` と `python tests/browser_ai_question_targets.py` です。
