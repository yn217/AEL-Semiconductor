# SEC-AUDIT-09 照合結果 (SEC-032〜036)

## 現行差分の照合

| 対象 | 実装差分 | 検証と残件 |
| --- | --- | --- |
| #629 | `coverage_dashboard.py` で同一軸の別選択を保持。d7fbf6b4 | 対象3件成功。 |
| #630 | 原文 Map の要求逆引きと版付き位置の実装を照合中 | 実ブラウザの受入証跡を別途確認する。 |
| #631 | `human_review_store.py` で推移的な承認依存を検査。8e723eb8 | 追加1件と既存3件成功。 |
| #632 | 外部実行 harness と権限・隔離の確認を照合中 | 外部 AI への実送信は未実施。 |
| #633 | `sec036_benchmark.py` の正確な集計と復旧検査。9eb17659 | 対象4件成功。10頁の測定を保存。500〜2000頁、実 PDF、UI、AI 性能は未測定。 |

関連差分は [実装証拠索引](SEC-IMPLEMENTATION-EVIDENCE.json) を参照。未確認の受入条件は完了扱いにしない。

対象: イシュー #642。方法は静的な読取り(Grep)のみ。テスト、UI実機、性能測定、Linux実行はすべて未実行。
docs/ と schemas/ は読んでいないため、SEC-025/032〜036 の正本との突合せは未実施。イシュー本文の記述が現コードで成立するかだけを確認した。
コード変更なし。製品実装率ではない。

## 確認結果

| 本文の主張 | 判定 | 根拠(ファイル:行) |
|---|---|---|
| api_read: snapshot/profile不一致409 | 確認 | api_read.py:302 |
| api_read: limit最大500 | 確認 | api_read.py:304-305 |
| api_read: HMAC cursor。path/queryに結合 | 確認 | api_read.py:306-315。cursorを除くqueryとpathをidentityに含め、hmac.compare_digestで比較 |
| api_read: 全record構築 | 構造のみ確認 | View.__init__ (api_read.py:34-)。件数上限の検証は未実行 |
| coverage_reportの集計 | 未確認 | `def coverage_report` はルート直下の .py に見つからなかった。所在不明で、記述との照合は未了 |
| SEC-025の24指標、全体/filter分母分離、階層union、Completion Gate | 未確認 | 実装を探していない。Coverage Dashboard の12画面を含め未着手と推定(推定であり確認ではない) |
| source_preview: 64KiBウィンドウ | 確認 | source_preview.py:20 `WINDOW = 64 * 1024` |
| source_preview: 増分UTF-8デコーダ | 確認 | source_preview.py:357 |
| source_preview: stat由来version tokenと途中変更の拒否 | 確認 | source_preview.py:349-351、361 |
| source_preview: indexed_line、byte→line | 確認 | source_preview.py:269-280。bisect の使用はこの範囲では未確認で、bisect_left は一覧用(:216) |
| PDF/DOCX/OCR/minimap/CropBox 等 | 未実装 | 対象6ファイルに `CropBox`、`MediaBox`、`minimap`、`docx`、`.pdf` の該当なし。ただし対象外のファイルは未検索 |
| reviews: 対象kindは4種 | 確認 | reviews.py:161 |
| reviews: decisionはapproved/rejectedのみ | 確認 | reviews.py:166 |
| reviews: Trace適格性の検査 | 確認 | reviews.py:169-170 |
| reviews: OS userをreviewer、previousReviewId | 確認 | reviews.py:173-177 |
| reviews: ChainMap overlay | 確認 | reviews.py:33-39 |
| reviews: 一括提案は1〜100件、staging→rename | 確認 | reviews.py:429-430、455 |
| 役割7種、REV-H 20種、evidence package、group承認、waiver | 未実装 | reviews.py に role の概念がない。getpass 由来のOSユーザのみ(reviews.py:173、293、330) |
| providers: ResponsesAdapter、timeout 120秒、max_output_tokens 12000 | 確認 | providers.py:263-269 |
| providers: 原文を untrusted data と扱う | 確認 | providers.py:282-337 |
| providers: API keyは環境変数 | 確認 | providers.py:276 |
| providers: capability検査、credentialなしはadapter未登録 | 確認 | providers.py:405-451 |
| providers: リダイレクト拒否とretry | 確認 | providers.py:233-250。本文に無い追加事実 |
| 7 adapter mode、File Exchange、Manual Session、MCP、receipt.json、subprocess | 未実装 | 6ファイル中 serve.py に該当4件のみ。内容は未精査で、adapterとの関係は未確認 |
| serve: RTL job復元 | 確認 | serve.py:1494 `LIMIT 32`。queued/runningをcanceledへ(serve.py:1437)。lazy restore は `_restore_pattern_job` (:1412) を確認 |
| serve: resume_rtl_job | 所在のみ確認 | serve.py:2829。snapshot一致、adapter、外部送信許可、capacity、checkpointの各検査の中身は未読 |
| serve: source_range_reader のLRU file handle 既定8 | 確認 | serve.py:44-52 |
| serve: bounded_assignments、ordered_assignment_batches のwindow 2×limit | 確認 | serve.py:419、445、462、520 |
| serve: MAX_PARALLEL_ASSIGNMENTS_PER_JOB | 補足 | 値は2(serve.py:198) |
| static_assets: 64entry LRU、stat前後確認 | 確認 | static_assets.py:25、43、62-64 |
| static_assets: 16KiB以上でgzip level1、ETag | 確認 | static_assets.py:66、71 |
| 2,000ページ性能、3.06M義務、cold/warm、p95、RSS | 未実行 | 測定コードも測定も未確認 |

## 本文との差異

- 本文の行数(api_read.py 306行 等)は未照合。wc を実行できなかったため。
- `coverage_report` の所在を特定できていない。本文は「既存を再利用する」としているため、子Issue化の前に所在確認が必要。

## 未実行・制限

- テスト、UI、性能測定、Windows/Linux比較: 未実行。
- docs/ の仕様との矛盾確認: 未実施。矛盾の報告なし。
- 既存Issueとの重複確認、204候補の分割妥当性: 未確認。
- 各判定は静的検索の結果で、検索語が実装と異なる命名なら見落としうる。「未実装」は「6ファイルで該当語なし」の意味。
- 独立レビュー: 未実施。

## 次工程への示唆

- 最優先は `coverage_report` の所在確認。
- 役割ベース認可(reviews.py)は現状ゼロで、I16 の前提確認が要る。
- adapter基盤(I20)は providers.py に Responses API のみ。File Exchange/CLI は新規実装になる。
