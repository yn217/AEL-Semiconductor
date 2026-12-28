# SEC-AUDIT-04 照合結果(イシュー #637)

## 追加実装の参照

| 対象 | 関連変更 |
|---|---|
| SEC-014 | 501c958d 原文範囲と独立shardの証拠履歴 |
| SEC-015 | bea6dc2e 否定判断の件数とレビュー消費 |
| SEC-016 | 3b70bf4a blind packageと隔離パス検証 |
| SEC-017 | 673deea9 意味差分の部分対応表示 |
| SEC-018 | 545b8ebe 重複レビュー隔離と証拠検証 |

関連実装の変更を確認できる。独立した受入判定は未実施。

対象: SEC-014〜018(原文根拠・独立AI抽出・意味差分・抽出漏れレビュー)。
方法: イシュー本文の主張を、リポジトリ直下の該当ファイルと突き合わせた静的照合。
コード変更なし。テスト・スクリプトは未実行(Bash が拒否されたため、Read/Grep のみ使用)。

## 全体所見
- イシュー本文の行数は現行ファイルと合わない。現行は resolver.py 397行、reviews.py 456行、semantic_trace_metrics.py 110行、spec_diff.py 196行、task_router.py 3753行。本文は 175/459/111/102/2780 行としており、調査後に増減したか、数え方が違う。
- 各ファイルが存在することと、主要な既存機能の存在は確認できた。
- 「追加」として挙げられた機能(fieldPath単位の根拠、Evidence Role、NO_REQUIREMENT 等、Pass A/B 管理、型付き意味正規化、SAT/SMT 接続)は、`Evidence Role|NO_REQUIREMENT|fieldPath` の grep で該当する実装が見つからなかった。確認範囲は *.py 全体。ヒットは無関係な SQL の PRIMARY KEY のみ。したがって未実装と判断できる。

## SEC-014 原文と抽出要求の対応
| 主張 | 結果 | 根拠 |
|---|---|---|
| Unicode scalar の1始まり列、終端 exclusive | 確認 | resolver.py:1(docstring) |
| textHash による変更検出 | 確認 | resolver.py:122, 202, 280 |
| semanticStatus=unsupported | 確認 | resolver.py:82-85(`_result`) |
| 相対位置の再解決(relocation) | 関数の存在のみ確認。動作は未確認 | resolver.py:185 `relocate_from_baseline`, :251 `relocate_batch_from_baseline` |
| 要求の原文アンカーは先頭8件のみ使用 | 確認 | task_router.py:2776 `[:8]` |
| fieldPath 単位の根拠、Evidence Role | 未実装 | 上記 grep |

reviews.py の承認可否検査(describe 等)は reviews.py:133 `describe`、:121 `_eligible` の存在までを確認した。検査内容の詳細は未確認。
判定: PARTIAL(本文の判定と一致)。

## SEC-015 要求なし・対象外判定
- task_router.py:27 のタスク種別一覧に `propose_na` がある。ResponsesAdapter の対応6種に含まれないという本文の主張は未確認(アダプタ側を未読)。
- NO_REQUIREMENT/NOT_APPLICABLE/UNCERTAIN/CONFLICT の分離、検索 manifest、否定判定の分母保持は未実装(grep でヒットなし)。
- 判定: REUSABLE/UNCHECKED(本文と一致)。

## SEC-016 複数AI独立抽出
- task_router.py:2755 `prepare_conflict_review_task`。docstring は「rationale-blind」。
- 有効な `implemented_by` Trace を要求する(:2760-2762)。したがって原文からの blind な要求抽出ではない。本文の主張どおり。
- 仕様アンカー・RTLアンカーとも先頭8件 `[:8]`(:2776, :2795)。9件目以降は黙って除外される。省略を示す出力は、確認した範囲では見当たらない(:2787-2789 に省略フラグはない)。D12 の指摘は妥当。
- 仕様 quote の `quoteTruncated` を保持(:2789)。`_span_excerpt` は既定 16KiB(:323)。
- 上限: slice 既定128KiB、context 既定1MiB、最大2MiB(:2756-2757, :2772)。slice の最大は256KiB(:2770)。本文に書かれていない値。
- Pass A/B/C/D 管理、残集合の再投入は未実装。
- 判定: REUSABLE/PARTIAL(本文と一致)。

## SEC-017 意味的差分解析
- spec_diff.py: add/remove/move/edit/move_and_edit/position_changed/ambiguous を確認(:76, :88-89, :150, :162-163)。100件ページングも確認(:195-196)。scope 文字列は "explicit REQ-ID heading paragraphs"。
- semantic_trace_metrics.py: 識別キー profileId/role/artifact/scope/kind と byte span(:11)。IoU>=0.8 は `intersection*5 >= union*4`(:32)。最大二部マッチング(:35-52)。KS=(1,5,10,20)(:10)。MRR(:110)。
- 意味等価・SAT/SMT・型付き正規化は未実装。
- 注意: 完全一致またはIoU は位置の一致であり、意味の一致ではない。
- 判定: REUSABLE/UNCHECKED(本文と一致)。

## SEC-018 抽出漏れ専用独立レビュー
- reviews.py: 4MiB 上限(:46)、fsync(:51)、staging の rename(:81, :455)を確認。
- 「review chain の分岐・破損検査」は reviews.py:100 `_history` の存在のみ確認。検査内容は未読。
- 原文逆方向レビュー、観点別 obligation、Finding/反証/再検査は未実装。
- 判定: PARTIAL/REUSABLE(本文と一致)。

## 受入項目の状況
受入項目(Unicode/CRLF、先頭8件超、truncated quote 等)ごとの既存テストの有無は未確認。tests/test_resolver.py、test_reviews.py、test_task_router.py、test_spec_diff.py、test_semantic_trace_metrics.py の存在だけ確認した。内容は未読。

## 未実行・未達
- 全テストの実行: 未実行。
- 全行監査: 未実施。
- 重複 Issue 照合、子 Issue 作成: 未実施。
- 独立レビュー: この場では不可のため未達。

## 仕様(docs/)との矛盾
docs/ は未読。矛盾の有無は未確認。docs/ は変更していない。
