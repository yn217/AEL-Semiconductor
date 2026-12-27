# v0.99b 詳細義務−受入対応台帳（33〜36章・候補）

基準commit: `a8fbc796f8fc65eaf8e70b5f0f0bde86ca19aeeb`（v0.99a）。
既存要求・受入ID・REM台帳・機械契約は変更しない。候補義務を追加する別レイヤーであり、正式承認・実装完了・DUT合格ではない。

## 成果物
- [readiness-detail-obligations.json](../../docs/readiness-detail-obligations.json): 51件のCAND-義務。本文根拠span、scope、受入・DEV・REM、正負の証跡計画。
- [validate_readiness_detail.py](../../tools/validate_readiness_detail.py): v0.99a検査を前提に追加レイヤーの構造を検査。
- [test_validate_readiness_detail.py](../../tests/readiness/test_validate_readiness_detail.py): 誤りを注入する検査ツールの試験。
- [readiness-detail-baseline-result.json](../../tests/readiness/readiness-detail-baseline-result.json): 実行結果・受入IDから候補義務への逆引き。

## 1. 前回の52件をどう扱ったか
前回の48要求と96受入を維持した状態で、33〜36の受入宣言ではなく各章の具体的な本文義務を根拠に候補IDを付与。単にPRDの上位要求へリンクを足さない。受入項目にない意味上の新仕様は導入しない。複数受入が同一義務を検査する場合は同じ候補に結合し、独立の不変条件を必要とする場合は候補を分割。受入全体の網羅保証ではない。

|対象|候補義務|対応する受入ID数|
|---|---:|---:|
|33 決定表 DT|11|16|
|34 動作組合せ OPC|16|19|
|35 探索 EXP|13|17|
|36 仕様漏れレビュー GREV|11|14|
|合計|51|66|

候補義務の段階はMVP 33、MVP部分11、後続7（受入項目の段階数と候補義務数は別単位）。v0.99aと合わせた96受入IDのうち、既存48要求に明示的な逆引きがなかった52受入IDに本文義務の候補対応ができた。構造上の候補逆引き欠落は0/96。ただし51件すべてunreviewed/not_run、正式な要求・受入の意味対応を独立承認していない。この結果だけでXREV2-001/016、G0/G5、REMを閉鎖しない。

## 2. 候補義務の契約
候補IDは `CAND-{DT|OPC|EXP|GREV}-{3桁}`。既存要求IDと別名前空間、機械スキーマや.sidecarへ投入しない。IDは位置・AT番号をそのまま流用しない。将来正式採用時に候補から正式IDへの対応と置換履歴を残す。

各record:
- obligation: 1つの実装上の意味義務を説明。
- sources: path、1始まり閉区間startLine/endLine、UTF-8で行をLF結合した文字列のSHA256、primary/support。Git blob SHAはsourceBlobsで別固定。
- acceptanceLinks: 既存ID・scope・targetStages・scopeNoteをv0.99aから保持。DEV/REMは受入リンクの和集合で、追加割当の承認を意味しない。
- scopeBoundary: MVP部分・後続の境界。M2の手動有限列挙とM3自動探索、M4 AI抽出を混ぜない。
- proposedEvidence: 正常条件と反例/拒否条件を明示。具体的な機械テスト実装、独立oracleや合格ログは別作業。
- reviewState=unreviewed、verdict=not_run。既存の要求一覧・受入表の判定を変更しない。

原文根拠例:
|候補ID|主な義務|関連受入|
|---|---|---|
|CAND-DT-002|0/false/保持/未定義/XZ/対象外を型と根拠で区別|DT-AT-04、DT-D02|
|CAND-OPC-013|異domain same_edgeの誤登録をM2で拒否（非同期探索はM3）|OPC-D03|
|CAND-EXP-004|target + cursorの原子的作業DB保存、障害rollback|EXP-AT-04、EXP-D03|
|CAND-EXP-013|任意精度件数・遅延ordinal、巨大分母のみで網羅完了としない|EXP-D05|
|CAND-GREV-010|revision/head/digest競合、後着409、履歴維持|GREV-D03|

## 3. 機械検査
既存v0.99aの結果を再実行し、保存済みbaselineと一致することを前提とする。14 blob（本文/補足11、baseline台帳・結果・検査3）と116個の異なるsource spanを固定して検査。primaryは各familyの本文区間だけを許可し、AT/D受入宣言の行を一次根拠にする循環参照を拒否。補足は指定済み契約に限定する。

以下を検出:
- 候補ID重複、形式不正、他family受入の誤接続、受入欠落、重複link。
- 後続/部分scopeの誤昇格、stage/DEV/REMの候補対応漂移、未承認候補の偽PASSや偽承認。
- 原本blob・span digestずれ、別familyへの一次根拠誤付け、受入行からの循環根拠、一次根拠なし、正負の証跡計画なし。
- 33〜36の66受入すべての候補逆引き、および前回52件の候補対応を確認。上位要求と候補義務の両方が同じ受入に接続されても受入を二重計上しない。

## 4. 規範の競合を無断解決しない
- 33 §10.2旧case key記述と追加同一性候補のprofile込みidentityは正式レビュー対象。CAND-DT-008は意味IDと表示順分離を記録し、実装codecの正式採用を決定しない。
- 34 §10/12の旧型とcombination-record/identity-review候補の具体型、relationとsemanticKeyは正式統合待ち。M2は限定条件での同一候補・人レビュー、複雑高次を自動統合しない。
- 35 §10のWorkItem再試行とstorage契約のrunのcanceled/stale/pause/resumeは粒度が異なる。項目の再試行でcancel済runの復活を許可したとは扱わない。作業DBのatomic cursorとFS/DB正本公開は別。
- 36旧GapRecord/historical fieldと追加GapAction/Review候補は承認正本を正式統合する必要がある。候補台帳は型を昇格させない。

## 5. 実行結果
2026-12-17 JST、Linux / Python 3.12.16。GitHub取得ファイルのblob SHAを照合後に実行。追加検査の構造PASS、formalReadiness=NOT_READY。追加unittest 21件、既存18件、合計39/39成功。strict exit 2を確認。

repo rootで再現:
```sh
python3 tools/validate_readiness_trace.py
python3 tools/validate_readiness_detail.py
python3 -m unittest discover -s tests/readiness -v
python3 tools/validate_readiness_detail.py --strict-readiness
```
exit 0: 限定構造のみ正常。1: 異常。2: strictで未承認のため正式準備未達。CIのrelease合格と直結させない。

## 6. 残件
- CAND51件の文意・適用範囲・参照先・細分化漏れを独立レビュー。意味的に不足があれば追加/分割し履歴を保持。
- 今回は33〜36に限定し、他章・拡張契約の自然言語義務や全enum・API/DDL・リンクは未監査。全要求の閉鎖を保証しない。
- 次の作業は既存97契約テストファイルの分類（実行可能runner/参照計算/未実装のvector）、再現可能な実行コマンド・生ログ・未実行理由の記録。続いてTaskManifest/readSet/writeSet/証跡ゲート。
- RTL/DUT、SVA、製品GUI/API/DDL、実ブラウザ、性能、独立承認、CIは今回未実施。v1.00正式凍結を延期。

## 現行版との区別

`python -B tools/audit_readiness_history.py` は基準コミットの Git blob から根拠142箇所を検証し、HEADとの差分を別途報告する。履歴を取得できない場合は失敗する。現行仕様の構造検査は従来の `validate_readiness_detail.py` を使用する。履歴の一致は現行仕様への適合や承認を意味しない。
