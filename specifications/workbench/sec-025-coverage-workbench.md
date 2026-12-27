# SEC-025 多軸カバレッジ

AI タスク計画の「多軸カバレッジ」から分類、軸、上流集合を選ぶ。開始後はチャンク単位で処理し、途中の中断と再開ができる。公開前の値を確定集計として表示しない。

## 契約

24分類をカタログに登録する。処理、定義、承認、到達、PASS、決着、実行を分離し、SAT/UNSAT は形式検査の決着として数える。PASS と無制限証明には読み替えない。原分母、除外、未処理、状態を保持し、階層集計は ID の union に相当する集合で計算する。フィルタは全体値を変更しない。

期待集合の生成元、版、scope、軸、選択 policy を snapshot ID に固定する。FIXED、PROVISIONAL、UNKNOWN を区別する。ゼロ分母の割合は null。記号領域の測度が未定義の場合は割合を表示しない。未処理や timeout を除外に変換しない。

## 上流選択

文書、物理単位、原文、抽出、対応、否定判定は source ledger を使う。観点は共通ライブラリを使用し、IP 観点を含まない暫定集合として表示する。根拠と独立 Pass は taskId で指定した計画 shard の既知集合を使う。外部セッション隔離は宣言だけでは承認しない。

参照は公開済み参照台帳、意味関係と RTL・検証対応は指定 graph version、形式検査は modelDigest、指摘は確定済み指摘台帳を使う。組合せは runId、シーケンスは runId を指定する。状態遷移には specDigest と dimension の state、transition、transitionPair を指定する。有限 policy の範囲を超える網羅性を示さない。

原文起点の独立省略レビュー、Checker 有効性、検証実行の正規集合は現時点で専用 binding が不足するため UNKNOWN とする。既知 graph 関係や shard の結果をプロジェクト全体の完全性に昇格させない。

## 台帳

SQLite の membership とグループ索引を使用する。チャンクごとに増分カウンタを更新し、公開時に ID 集合 digest を保存する。source ledger の監査イベントが連続した ENTRY_CHANGED のみの場合、COV-003/005/006 は差分更新できる。分母変更や別世代では再構築が必要となる。旧 snapshot を保持し、同一 project/scope/profile に限り履歴を参照できる。版比較は追加、削除、状態変更を分け、旧承認を継承しない。

局所試験は `python -B -m unittest discover -s tests -p test_coverage_workbench.py`。合成測定は `python -B tests/benchmark_coverage_workbench.py`。実ブラウザ受入と既存全件照合は未検証である。
