# SEC-023 形式検査

AI の原文解釈と数学的な検査を分離する。AI/API を使わず、明示的に入力したモデルを検査できる。原文の正しさや RTL との等価性は Solver の結果だけでは確定しない。

## 操作

AI タスク計画の「形式検査・反例」でモデル JSON を確認し、保存する。作成者と異なる担当者が承認した後、検査を小さなチャンクで実行する。一覧から義務を選ぶと原文引用、型付き式、Solver 結果、SMT-LIB、反例を確認できる。未決着の再実行は旧結果を保持する。静的検査の仮定感度は別操作で実行する。

入力の `evidence` は occurrenceId と一意に一致する quote の組を指定する。プレビューの根拠 ID を各 `evidenceRefs` に指定する。引用が原文で一意に解決できない場合は登録できない。モデル、仮定、検査義務は同じ snapshot/profile/原文版に固定される。

## モデル

`types` は記号名から型への辞書である。型は bool、int、幅と signed を明示した bv、値一覧を持つ enum、index/value 型を明示した array をサポートする。式は `{"op":"var","name":"x"}`、`{"op":"lit","type":{"kind":"bool"},"value":true}`、または op と args の AST で記述する。暗黙 cast は行わない。extend、truncate、reinterpret には対象 type を指定する。X/Z、任意コード、未対応演算は BLOCKED となる。

`assumptions` は id、origin、expression、evidenceRefs を持つ。origin は EXPLICIT、ASSUMPTION、ENVIRONMENT、RTL を区別する。全仮定を背景制約として使うため、承認時に循環依存と過剰制約を確認する。`approximation` は EXACT、OVER、UNDER、UNKNOWN を指定する。近似結果から無制限の保証を導かない。

`obligations` は id、kind、origin、evidenceRefs、terms を持つ。GAP は domain と guards、OVERLAP/EXCLUSION/PRIORITY は a と b、EFFECT_CONFLICT は a、b、target、effectA、effectB、IMPLICATION/EQUIVALENCE は a と b を使う。その他の静的検査は condition を使う。優先順位や有効 guard は原文に基づき明示する。REPLAY は expression と witness を指定する。モデル未承認や仮定矛盾の場合、検査結果を保証に昇格させない。

有限検査は mode=BMC、bound、state、clockDomain、initial、transition、bad を指定する。状態変数の次値は `next.<状態名>` を使う。未拘束の次値は非決定的である。0 から各深さを順に調べるため、延長できない短い反例も保持する。複数クロック間の scheduler は未対応で BLOCKED とする。UNSAT は指定境界内に反例がないことを示す。

## Solver と制限

Windows amd64 の z3-solver 4.13.4.0 wheel を使用する。配布メタデータのライセンスは MIT。Boolean と Bit Vector に加え、整数と配列の限定演算を利用する。Solver はローカルの別プロセスで動作し、時間制限と AST サイズ制限を設ける。静的検査は push/pop を使用し、同じモデル内の決着済み結果を再利用する。仮定感度は最大16仮定を対象とし、unsat core の最小性は保証しない。

反例の独立再評価はスカラー演算に限定する。未割当値や配列は UNKNOWN とする。証明 certificate、無制限の帰納証明、PDR、liveness、CDC scheduler は未実装である。Solver 結果と人のレビューは別に扱う。プロセスメモリの OS 強制上限と実ブラウザ受入は未検証。

局所試験は `python -B -m unittest discover -s tests -p test_formal_solver.py` と `python -B -m unittest discover -s tests -p test_formal_workbench.py`。測定は `python -B tests/benchmark_formal_workbench.py`。
