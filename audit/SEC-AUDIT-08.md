# SEC-AUDIT-08 照合結果(SEC-029〜031 / #626〜628)

## 現行差分の照合

| 対象 | 実装差分 | 検証と残件 |
| --- | --- | --- |
| #626 | `extraction_eval.py` の未確定対応を F1 と判定に反映。37eb6f09 | 対象15件成功。実製品の未知の Recall は未確定。 |
| #627 | `golden_dataset.py` の重複 case と IP 集合の検査。8f62f62e | 対象10件成功。独立した実仕様の裁定は未確認。 |
| #628 | `mutation_workbench.py` の判定と gold 対応を拘束。8f5eb29a | 対象22件成功。gold ID と expectedFindingRefs の一致が必要。 |

評価 UI と実データによる独立受入は未確認。関連差分は [実装証拠索引](SEC-IMPLEMENTATION-EVIDENCE.json) を参照。

対象: Issue #641。静的読取のみ。テスト・スクリプトは一切未実行(下記「未実行」参照)。コード変更なし。

## SEC-029 AI分析性能評価

| 確認項目 | 結果 | 根拠 |
|---|---|---|
| span検証(profileId/role/artifact/scope/kind、byteStart<byteEnd) | 一致 | semantic_trace_metrics.py:11, 14-19 |
| exact一致 / IoU>=0.8 近似一致 | 一致(`intersection*5 >= union*4`) | semantic_trace_metrics.py:29-32 |
| 最大二部マッチングで一候補の複数role重複充当を防止 | 一致 | semantic_trace_metrics.py:35-52 |
| 代替正解集合を混合しない | 一致(代替ごとに件数計算し max) | semantic_trace_metrics.py:79-82 |
| Recall/Precision/Complete@1,5,10,20、MRR、wrongScope、duplicates | 一致 | semantic_trace_metrics.py:10, 77-86, 101-110 |
| 重複候補が順位を消費 | 一致(None を unique に入れ位置を保持) | semantic_trace_metrics.py:65-73 |
| resolved のみ集計、unknown/error/truncated/ambiguous は別件数 | 一致 | semantic_trace_metrics.py:93-99, 107 |
| resolved限定平均と全件性能の区別 | 注意: 全期待ケースを分母にした値・上下限は出力しない。resolved限定平均のみ | semantic_trace_metrics.py:101-105 |
| 近似span一致は意味一致でない | 注意: 位置の重なりのみで判定 | semantic_trace_metrics.py:31-32 |
| 実行前後fingerprint・exit code保持 | 確認(エビデンス用。AI評価runの再現性保証ではない) | acceptance_audit.py:147, 249, 289, 315-316 |

未実装(コード検索で該当なし。不存在の証明ではない):
- 30 EVAL指標registry、要求単位 Recall/Precision/F1、部分field score と完全要求scoreの分離、1:N/N:M正規化、否定誤判定・原子性などの指標。
- 比較方式A〜F、ablation、固定予算/固定品質比較、反復統計・bootstrap、資源/費用/人間工数計測、評価run manifest。
- 分母0の null は一部あり(semantic_trace_metrics.py:103-105, 108)。未実行・打切りを期待集合に残した上限/下限併記は無し。

判定: PARTIAL(検索span評価の再利用部品のみ)。Issue記載と一致。

## SEC-030 Golden Dataset

| 確認項目 | 結果 | 根拠 |
|---|---|---|
| Git blob SHA 40桁検証 | 一致 | check_semantic_fixture.py:18 |
| root内path / 重複path | 一致 | check_semantic_fixture.py:18-20 |
| checkout の hash-object と pin 一致 | 一致 | check_semantic_fixture.py:21-23 |
| cat-file blob 取得 | 一致 | check_semantic_fixture.py:24 |
| byte範囲・UTF-8 quote完全一致 | 一致 | check_semantic_fixture.py:38-40 |
| case ID重複検査 | 一致 | check_semantic_fixture.py:47-50 |

未確認/未実装: quote一致は意味正解を保証しない。dataset manifest(datasetId/revision/familyId/split 等)、独立oracle、裁定、family単位split/holdout隔離、gold分類(EXPLICIT 等)、IP別fixture、長文fixture、Dataset Workbench は該当コードを確認できず(不存在の証明ではない)。

判定: PARTIAL(原文固定・引用検証のみ)。Issue記載と一致。

## SEC-031 Mutation Testing

| 確認項目 | 結果 | 根拠 |
|---|---|---|
| 2値: 同名独立1bit入力を仮定、continuous assignment と observed equality、最大8変数全探索 | 一致 | boolean_trace_check.py:94-129(8変数: 112) |
| 結果 counterexample / consistent / unknown | 一致 | boolean_trace_check.py:123, 128, 127 |
| guard成立なしは unknown | 一致 | boolean_trace_check.py:126-127 |
| 4値: 最大6変数 0/1/X/Z、guard確実true範囲、unknownGuards記録 | 一致 | boolean_trace_check.py:173-206(6変数: 189、unknownGuards: 206) |
| 幅不明/非1bitは unknown | 確認 | boolean_trace_check.py:89-92, 110, 187 |
| SV全体等価性・時間検証ではない | 一致(docstring) | boolean_trace_check.py:1-4 |

補足: 仕様書mutationではないが、RTL側のFIFO mutation実行(MUTATIONS, mutation_cases)が tests/run_fifo_decisions.py と tests/test_fifo_mutation_selection.py:7-20 に存在する。Issueの「mutation検索は結果なし」より範囲が広い点を報告する。ただし本監査では内容を精査していない。

未実装(該当なし。不存在の証明ではない): 50 MUT operator registry、AST/span変異器、変異別artifact・manifest、等価/不正/観測可能性の裁定、KILLED/PARTIAL/SURVIVED 等の結果分類とscore(厳密/裁定済み別表示)、blind/differential runner、clean control。

判定: PARTIAL(限定oracleのみ再利用可)。

## 仕様との矛盾
docs/ は変更していない。Issue本文と実コードの重大な矛盾は無い。上記のRTL mutation既存分のみ補足。

## 未実行
- 受入試験(完全/部分一致、重複、別instance、分母0、4値、等価変異ほか)は未実行。対応テストの有無も未確認。
- semantic_trace_metrics / check_semantic_fixture / boolean_trace_check の実行、性能実測、500〜2000ページ負荷は未実行。
- 子Issue作成と既存Issueとの重複照合は未実施。
- `spec_expression` の中身(parse_condition/parse_expected)は未読。
- Bash が拒否されたため git ls-files、既存audit一覧、テスト実行は未実施。
