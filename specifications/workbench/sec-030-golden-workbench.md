# SEC-030 Golden Dataset

Dataset Workbench から公開開発用の合成候補40ケースを生成できる。FIFO、DMA、NoC、Cache、AXI、CSR、CDC、Power、IRQ、Memory の正常、例外、未定義、矛盾を含む。外部規格の正解を表す資料ではない。

生成候補は未承認。作成者と異なる担当が独立抽出用一覧を取得し、ケース ID ごとの要求文配列を登録する。第三の担当が原文と双方の差分を確認し、差分ごとに根拠と判定を保存する。未解決があれば評価用出力を許可しない。承認後の出力を SEC-029 の正解データ登録に使用する。

独自の候補はローカル JSON を指定して取り込める。契約は `contracts/schemas/golden-dataset-v1.schema.json`。文書系列と原本ハッシュを跨ぐ split 重複を拒否する。HOLDOUT は `.sael-workbench/golden-private/` 配下の原本と、ローカルの `.sael/coverage/golden-access.json` にある `datasetAdmins` の OS ユーザー名を要求する。アクセスは監査記録に残す。

公開合成候補はリポジトリに正解が含まれるため、秘匿 holdout として利用できない。ローカルユーザー名と担当入力は組織認証の代替にならない。実運用では OS のアクセス制御と独立した評価環境が必要。実仕様の利用許諾、正解の意味一致、正式な人間裁定は個別に確認する。

FIFO oracle は明示条件だけを評価し、Full と同時 Read の未定義領域を保持する。一般の規則と FSM の競合も別状態で返す。性能用原文はチェックポイントとなる50ページ単位のファイルを生成し、既存チャンクのハッシュを検査して再開する。意味評価の正解には使用しない。

対象検証は `python -B -m unittest discover -s tests -p test_golden_workbench.py` と `node --check viewer/services/planner-workbench.mjs`。
