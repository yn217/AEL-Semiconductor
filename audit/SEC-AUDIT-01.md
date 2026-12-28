# SEC-AUDIT-01 SEC-001〜004 既存原文基盤の実装照合結果

対象イシュー: #634(親 #597、対象 #598〜601)。ブランチ issue/634。
方法: 静的なコード読取のみ。**テストは全て未実行**(後述)。行番号は作業時点のファイルによる。
判定語: VERIFIED / IMPLEMENTED / PARTIAL / REUSABLE / MISSING / UNCHECKED / CONFLICT(イシュー定義どおり)。
いずれのテストも実行していないため、VERIFIED は 1 件も付けない。

## 実行状況
- 未実行: tests/test_document_source.py、test_source_inventory.py、test_source_completeness.py、test_coverage_report.py、test_spec_import.py、test_source_diff.py、test_resolver.py。ツール権限によりテストの一括実行が拒否されたため。
- 実行したのは grep / wc / sed による読取のみ。
- 「テストが存在する」ことは確認したが、通過は未確認。

## イシュー本文の記述への訂正(重要)
イシューは source_index.py を「関数一覧のみ」確認とし、原文棚卸しは未実装の前提で書いている。実際には次のモジュールが既にあり、イシューの調査範囲外だった。
- source_inventory.py(403行): Markdown の SourceUnit 棚卸し。
- source_completeness.py(82行): 抽出完了判定。
- source_archive.py(253行): 原文アーカイブ(今回は内容未精査)。
- tests/test_source_inventory.py、test_source_completeness.py、test_inventory_scale.py、benchmark_source_inventory.py、test_source_archive.py。
A01/A10/A11/A12 の「新規実装」前提は、これらとの重複確認が先に必要。

## SEC-001 原本登録・抽出(#598)  判定: PARTIAL(コード確認、受入未完)
確認できた(コード上):
- 64MiB 上限: document_source.py:9, 68-72。16MiB text 上限: :10, 114-115。10000 単位上限: :11, 79, 107-108。
- 暗号 PDF 拒否: :77-78。DOCX の DOCTYPE/ENTITY 拒否: :88-89。DOCX XML 上限: :85-86。
- 原本 SHA256: :120-121。file_hash は 1MiB streaming と cancel: :15-23。
- verified_hashes は 4 worker / 8 pending、前後の version(stat)比較で変化検出: :26-64。
- plan は spec root 制限・ignore 除外・既存 Artifact 重複拒否・planDigest: :124-147。
- publish は publication_lock 下で再読込・digest 照合・原本再ハッシュ(:150-183)。
- 失敗時は作成済みファイルを unlink(:179-182)。
- 原本は読取のみ(書込 open なし)。
- 暗号 PDF・巨大原本・DOCX の試験は tests/test_document_source.py に test_docx_provenance_and_staleness(:43)、test_pdf_page_locations(:77) 等があるが、暗号 PDF・64MiB 超・XML entity の個別テストは確認できない(未確認)。
不足(調査範囲):
- extract は read_bytes で原本全体をメモリに読む(:70)。ページ checkpoint、障害後再開、未解析範囲の永続台帳なし。
- publish は Markdown と sidecar の 2 ファイルを非 atomic に作る(:173-178)。unlink による巻戻しは process kill では働かない。spec_import の atomic directory 公開とは方式が異なる(途中 kill 試験は未確認、MISSING)。
- 未対応形式を含む棚卸しなし(拡張子が pdf/docx 以外は拒否、:103-104, 130)。
- 空白ページ PDF の test_pdf_page_locations は空白ページのみで、画像のみ/解析失敗との区別は検証されていない。
spec_import.py(152行): Markdown 向けの plan/apply と atomic 公開。再利用可(REUSABLE)。ただし今回は全文を精査しておらず、イシューの記述(1024 範囲/256KiB、publication_lock、atomic rename)は未再確認(UNCHECKED)。

## SEC-002 構造抽出(#599)  判定: PARTIAL
- PDF のページ単位テキスト: document_source.py:81。DOCX の段落テキスト(tab/br 含む): :91-101。改行正規化: :112。unit/firstLine/lastLine: :117。これは再利用可。
- DOCX は root.iter(W+"p") で全段落をフラット列挙するため、表の行・セル、結合セル、脚注・ヘッダ・フッタ(別 XML)の構造情報なし。表内段落は区別なく混在する(MISSING)。
- PDF の bbox、図、数式、読み順、UNKNOWN_REGION なし(MISSING)。
- 空白ページ: `page.extract_text() or ""`(:81)で空文字となり、状態区別なし(MISSING)。
- Markdown 側は構造抽出が既にある: source_inventory.py の units()(:154)が heading / paragraph / list_item / table_header / table_cell / footnote / code_block を扱う(冒頭 docstring :1-8)。空セルは明示 unit(tests/test_source_inventory.py:138)、脚注(:169)。A06「Markdown 構造抽出」は既存と重複する可能性が高い(IMPLEMENTED、未実行)。
- 既存 Markdown 互換を保つため、構造化 artifact は追加方式とする(document_source の返却タプルを変えない)。

## SEC-003 永続 ID・版対応(#600)  判定: PARTIAL / UNCHECKED
- Artifact ID は出力先相対パスの hash(document_source.py:139)。path 移動で ID が変わる(MISSING: 永続 Source ID)。
- Anchor ID は project_init.py:217 で "ANC-SPEC-"+Requirement ID。
- 内容由来の unit id: source_inventory.py:156-166 の docstring と実装で、「段落挿入で他 unit の ID が変わらない」「重複は occurrence で区別」を実装している。test_ids_are_unique_stable_under_insertion_and_deterministic(tests/test_source_inventory.py:151)が対応する試験。ただし対象は Markdown 1 artifact 内の unit で、PDF/DOCX 原本をまたぐ ID ではない。未実行。
- 原文 hash と textHash: resolver.py:122, 135, 167, 202, 280(sha256 による再配置確認)。resolver.relocate_from_baseline(:185)、relocate_batch_from_baseline(:251)は旧版基準の再配置候補を返す。docstring は「レビュー用候補」とする(:188)ため、自動承認継承ではない。
- source_diff.py: alignment(:141)で版間の行対応。split/merge lineage や曖昧対応の保持は確認できない(MISSING)。
- project_init.py、model_loader.py(2081行)の ID 付与は全文未精査(UNCHECKED)。schemas/ に Source/Occurrence 用 schema は見当たらない(MISSING)。grep では sourceId / lineage は combination 系にしか現れない。
- 旧版承認の継承制御: 該当コードを確認できていない(UNCHECKED)。

## SEC-004 coverage 分母(#601)  判定: REUSABLE(検証 coverage)/ 原文 coverage は PARTIAL
- coverage_report.report(coverage_report.py:28): 分母は登録 Requirement(leaf・非 deprecated・profile 適用、:105-106)の acceptance と obligation。obligation 未登録は `or [None]`(:109)で残る。
- applicable / NA / undecided を分離(:75-84)。plan / implementation / evaluated / passed を分離(:152)。
- synthetic run 除外(:16, 63)、run_id 選択(:63)、分母 0 は percent=None(:25, 91)、summary_only(:157)。
- 原文棚卸し側: source_inventory.build(:328)は unit 数・disposition 別件数・unprocessed 件数・complete を返す。source_completeness.extraction_status(:42)は「未取得・未処理・要確認」を残し、unit が 0 件なら complete=false(:48 の bool(spec))。partial anchor は needs_confirmation で未完了扱い(source_inventory.py:335-338)。これはイシューが必要とする「未処理集合の保持」の一部に該当(IMPLEMENTED、未実行)。
- 不足: PDF/DOCX の未解析ページを分母に入れる仕組み、期待集合 manifest、provisional denominator、抽出義務と検証義務の分離は確認できない(MISSING)。status は Markdown 棚卸し由来のみ。
- 既存 verification coverage の意味は変更しない。

## 残件分割(A01〜A14)への影響
- A06(Markdown 構造抽出): 既存実装あり。新規実装でなく不足差分(試験欠落)の確認に縮小すべき。
- A10〜A12(期待集合・処理台帳・原文 coverage): source_inventory / source_completeness を拡張する形で再設計。PDF/DOCX 側の入力(A03〜A05)が前提。
- A03(PDF checkpoint)・A04(DOCX 表)・A05(bbox): 完全に未実装。MISSING。
- A08・A09(永続 ID・lineage): Markdown 内容由来 ID は部分的に既存。原本横断の ID と lineage は未実装。
- 子 Issue 化前に、既存 Issue/PR との重複照合(gh による確認)は今回未実行。

## 仕様(docs/)との矛盾
docs/ は変更していない。今回 docs/ の該当節(原文棚卸し契約)は精読しておらず、矛盾の有無は未確認。source_inventory.py は docstring で「docs は未採用の schema」と述べている(:8)。

## 未達・制限
- 全テスト未実行(権限拒否)。VERIFIED 判定なし。
- model_loader.py / project_init.py / source_archive.py / spec_import.py は全文未精査。
- 独立レビュー、別 OS 実行、既存 Issue/PR 照合は未実施。

## 現行実装との再照合

以下はコードと試験ファイルの静的照合であり、この監査で受入試験は再実行していない。上記の調査時点の不足記述は履歴として残す。

| 要求 | 実装と証跡 | 未確認の受入 |
| --- | --- | --- |
| SEC-001 | [spec_inventory.py](../src/sael/core/spec_inventory.py)、[spec_inventory_sources.py](../src/sael/core/spec_inventory_sources.py) に原本 inventory と原本 digest 保持。commit `e6d89afc`。 [test_spec_inventory_preservation.py](../tests/unit/test_spec_inventory_preservation.py) | 実 PDF/DOCX の破損・暗号化・上限超過、実プロセス kill と再開後の原本非変更を組み合わせた受入は未確認。 |
| SEC-002 | inventory の原文位置と原本状態を再利用。上記 inventory 試験を参照。 | PDF の画像のみの領域、座標・読み順、脚注、DOCX 結合セル・図表の実ファイル網羅は未確認。未解析領域を完了と見なせない。 |
| SEC-003 | [source_identity.py](../src/sael/source/source_identity.py)、[source_identity_import.py](../src/sael/core/source_identity_import.py)。commit `eb40f428` は identity preview/manifest を parser 入力へ拘束。[test_source_identity_integrity.py](../tests/unit/test_source_identity_integrity.py) | 実文書の移動・分割・結合・曖昧一致と承認継承を一連で再現する受入は未確認。 |
| SEC-004 | [source_coverage_ledger.py](../src/sael/source/source_coverage_ledger.py) の所有権・根拠検査。commit `5ff1bb8b`。[test_source_coverage_integrity.py](../tests/unit/test_source_coverage_integrity.py)、[test_source_coverage_ledger.py](../tests/unit/test_source_coverage_ledger.py) | 未解析原文を含む大規模分母、障害復旧、既存 verification coverage との全経路互換は未確認。 |

判定は IMPLEMENTED/PARTIAL のコード確認範囲に限定する。VERIFIED には各要求の受入実行結果と実原本の証跡が必要。
