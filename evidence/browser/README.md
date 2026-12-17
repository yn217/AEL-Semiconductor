# Workbench 内蔵ブラウザ操作記録

workbench-probe.json は tests/inapp_workbench_server.py と tests/inapp_workbench_probe.mjs が収集した操作結果です。DEMO 同期 FIFO fixture を使用しました。

記録の sourceFingerprint は acceptance_audit.evidence_fingerprint() で計算した対象ソースのハッシュです。このディレクトリはハッシュ対象外です。再実行時は次のコマンドでローカルに起動し、表示された URL を Codex の内蔵ブラウザで開きます。

    python tests/inapp_workbench_server.py --port 18992 --report .sael-cache/inapp-evidence-probe.json

報告は当該 viewport の操作検査に限定されます。ブラウザの版、DPR、画面画像、独立した人のレビューは記録していません。全画面サイズや性能目標の受入は未判定です。
