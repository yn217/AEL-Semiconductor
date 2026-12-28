# SEC-AUDIT-07 照合結果: SEC-025〜028 網羅性・完了判定・再投入・差分再分析

## 現行差分の照合

| 対象 | 実装差分 | 検証と残件 |
| --- | --- | --- |
| #622 | `coverage_metrics.py` の除外 ID と旧版集計を検査。e9f1ecd1 | `test_coverage_metrics` と `test_coverage_metric_integrity` の17件成功。 |
| #623 | `completion_gate.py` の対象外判断による原本整合性検査の迂回を防止。8637966c | 対象18件成功。全 Gate の実案件承認は未確認。 |
| #624 | `requeue_scheduler.py` の版変更時に旧処理・承認を失効。dc780661 | 対象20件成功。外部実行を含む復旧の独立受入は未確認。 |
| #625 | 差分再利用の根拠拘束と再投入 manifest。25ac7197 | 対象10件成功。Pass 割当と実ブラウザ受入は未確認。 |

関連コミットは [実装証拠索引](SEC-IMPLEMENTATION-EVIDENCE.json) に記録する。既存の調査記録は当時の状態を示す。

対象イシュー: #640。親 #597、前工程 #639、対象 #622〜625。
方法: 静的な読取りのみ。テスト・コマンド・UI は一切実行していない。コード変更はしていない。docs/ も変更していない。
`docs/` の SEC-025〜028 の正本は読んでいない。イシュー本文の記述を、現行コードとだけ照合した。

## 総括

イシューの主張(既存実装の挙動と、追加が必要な項目)は、確認できた範囲でほぼ妥当。
ただし次の乖離がある。

1. 行数が一致しない。イシューは coverage_report.py 176行、acceptance_audit.py 111行、checkpoint_evidence.py 34行、change_impact.py 113行、combination_impact.py 188行と書いている。現行は次のとおり(最終行番号で確認)。
   - coverage_report.py: 249行
   - acceptance_audit.py: 326行
   - checkpoint_evidence.py: 33行
   - change_impact.py: 197行
   - combination_impact.py: 187行
   - task_router.py: 3753行(イシューは2780行の関連関数と記載)
   調査時点より後に変更された可能性がある。関数の挙動は下記のとおり、ほぼ記述どおり。
2. 24指標 registry、30 gate registry・DAG、retry/再投入 queue、Source lineage 差分、reuse certificate は、確認できた範囲では未実装。「追加」項目の位置づけは妥当。いずれも PARTIAL という判定を支持する。

## SEC-025 多軸カバレッジ

| 主張 | 結果 | 根拠 |
|---|---|---|
| leaf かつ非 deprecated の Requirement と acceptance から義務を集計 | 確認 | coverage_report.py:104-110 |
| 義務未登録 acceptance を仮行として残す | 確認 | coverage_report.py:109 (`or [None]`) |
| applicable/NA/undecided の分離。NA は承認が必要 | 確認 | coverage_report.py:111-117 (`approved_na` かつ `approved`) |
| 承認、valid Trace、解決済み anchor を要求 | 確認 | coverage_report.py:32-37 |
| 部分リンクの Pattern を除外 | 確認 | coverage_report.py:126-130 |
| plan→implementation→evaluated→passed の段階評価 | 確認 | coverage_report.py:133-153 |
| current かつ非 synthetic の run のみ使用、複数 run は選択を要求、合成しない | 確認 | coverage_report.py:60-66, 138-147 (`select_baseline_run`)。measurements() は 14-25 |
| functional coverage は別表示、分母0は null | 確認 | coverage_report.py:25 (percent)、167-171 (件数のみ)。行93 の分母0も null |
| summary_only は行を保持しない | 確認 | coverage_report.py:157, 172-173 |
| pattern 別 group は同一義務が複数 group に出る | 確認 | coverage_report.py:165-166 |
| 分母は登録済み義務と義務未登録 acceptance のみ。原文全体の抽出漏れは検出不可 | 確認 | coverage_report.py:183 の `denominatorScope` 文字列 |
| 24指標 registry、期待集合 E/V/A/X、分母状態 FIXED/PROVISIONAL/UNKNOWN/SUPERSEDED、階層 ID 和集合集計、bitmap | 未実装(確認範囲) | 4ファイルを読み、全 *.py を `PROVISIONAL` 等で検索。該当は coverage_report.py に無い。他2ファイルの一致は coherency_contract.py と tests/test_arbitration_contract_model.py のみで、本件との関連は未確認 |

補足: 率は group 内の件数比で、平均は使っていない(coverage_report.py:88-93)。ただし分母が上流未解析かどうかは反映されない。

## SEC-026 完了判定

| 主張 | 結果 | 根拠 |
|---|---|---|
| AT-ID(docs/05)と UIA-ID(07系)の期待集合を mapping と厳密比較 | 確認 | acceptance_audit.py:75-82。WEB-AT-NN(docs/27)も比較に含む(イシュー未記載) |
| test の path/suffix/存在、Python test method を AST で検査 | 確認 | acceptance_audit.py:112-120 |
| `--run` は選択 ID のみ実行。command/start/end/exit code/環境/fingerprint を記録 | 確認 | acceptance_audit.py:243-249, 273-309 |
| 実行前後の fingerprint 差で証跡無効 | 確認 | acceptance_audit.py:314-319 |
| acceptance は unverified のまま。exit0 を正式承認としない | 確認 | acceptance_audit.py:256 |
| fingerprint は指定ファイル群・拡張子の範囲 | 確認 | acceptance_audit.py:147-169。環境や外部依存は含まない |
| checkpoint_evidence は current 非 synthetic、multiple/stale/demo/blocked/not_run を区別 | 確認 | checkpoint_evidence.py:19-26 |
| 30 gate registry、L0〜L6 DAG、状態集合、完了 manifest の atomic 保存と STALE 化 | 未実装(確認範囲) | 確認した各ファイルに該当コードなし。`NOT_EVALUATED` 等の全 *.py 検索でも該当なし |

注意: 記録済み証跡の鮮度判定は acceptance_audit.py:46-70, 172-196, 209-233 にあり、イシューの「既存の受入証跡と鮮度判定」はこの部分と対応する。ただし AT-ID 単位であり、gate 単位ではない。

## SEC-027 未処理自動再投入

| 主張 | 結果 | 根拠 |
|---|---|---|
| TaskRouter.plan が provider を絞り、不在なら incomplete_search/needs_input、未処理 slice を保持 | 一部確認 | task_router.py:1054(plan)、1079, 1096, 1100 で RoutePlan 生成。provider 絞込条件と予算計算の中身は未読 |
| prepare_requirement_task は streaming 分割、既定128KiB、preamble 内容 | 未確認 | task_router.py:2590 の位置のみ確認。本体は未読 |
| validate_requirement_response の上限(candidate 最大100、unresolved 最大500) | 確認 | task_router.py:2678-2679 |
| pattern_obligation_coverage は割当義務と obligationRefs の積集合を返す | 確認 | task_router.py:2578-2587 (`uncoveredObligationIds`) |
| execute_requirement_assignment の単一実行 | 位置のみ確認 | task_router.py:2743。本体は未読 |
| 永続的再投入 scheduler、lease/fencing、retry 状態機械、同一失敗の無限 loop 停止 | 未実装(確認範囲) | task_router.py の `retry`/`backoff`/`fencing`/`RETRY_WAIT`/`ESCALATED` 検索で該当なし(`lease` は 2622-2650 のソース読取り用で別物) |

イシューの「上限到達時に残義務を自動生成することは未確認」という記述は、確認範囲では矛盾しない。

## SEC-028 仕様変更差分再分析

| 主張 | 結果 | 根拠 |
|---|---|---|
| change_impact.compare は同一 project/profile の別 snapshot を比較 | 確認 | change_impact.py:30-34 |
| 7種の kind の digest/source hash 差を added/removed/source_changed/record_changed に分類 | 確認 | change_impact.py:4-5, 47-57 |
| 旧新両方の edge、multi-source BFS で最短経路 | 確認 | change_impact.py:75-138 |
| 間接到達 Artifact を terminal とする局所方針 | 確認 | change_impact.py:126-134。完全性保証には使えないというイシューの指摘も妥当 |
| meaning_digest は projection、set 正規化、重複拒否、未知 field 拒否。5種の digest 分離 | 確認 | combination_impact.py:35-38, 59-77 |
| DependencyIndex.scope は provider 欠落/上限で unknown、digest=None | 確認 | combination_impact.py:97-128 |
| impact の原因分類、新旧 reverse edge の和集合、既定500000 visit、超過時 complete=False と frontier | 確認 | combination_impact.py:131-175 |
| frontier は正確な queue checkpoint ではない | 確認 | combination_impact.py:163-166。再計算起点のみで、探索中の queue は保存しない |
| Source ID lineage(UNCHANGED/MOVED/…)、否定依存、reuse certificate、旧 PASS 非継承 | 未実装(確認範囲) | 該当ファイルに無い。SPLIT/AMBIGUOUS 等の全 *.py 検索でも該当なし |

補足(イシュー未記載の注意点): combination_impact.impact は消費者の探索を cause ごとに独立に行い、`visits` は全 cause の合計で数える。上限超過時の frontier は、中断した cause と、それより canonical 順が後の cause のみで、完了済み cause の再利用は想定していない。

## 実行状況

- テスト: 未実行(pytest 未導入の指示により python 直接実行が前提。今回は静的確認のみ)。
- 全 *.py に対する網羅検索: `PROVISIONAL`、`NOT_EVALUATED`、`WAIT_DEPENDENCY`、`RETRY_WAIT`、metric/gate registry、reuse certificate、`SPLIT`、`AMBIGUOUS` のみ。それ以外の語での未実装確認は未実行。
- task_router.py の plan/prepare_requirement_task/execute_requirement_assignment の本体読取り: 未実行。
- docs/ の SEC-025〜028 正本との照合: 未実行。
- 既存 Issue との重複確認、子 Issue 作成: 未実行(イシューも未実施と明記)。
- 独立レビュー、別 OS での実行: この場でできないため未達。

## 仕様との矛盾

docs/ を変更していない。報告すべき正本との矛盾は、今回の確認範囲では見つかっていない(正本は未読)。
