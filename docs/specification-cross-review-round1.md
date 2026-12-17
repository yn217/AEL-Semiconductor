# 横断レビュー第1回 v0.25
基準commit 35ea3d9a491f19eb9d5b04dd533567b5a24058d4。今回は33〜36、77/78、追加API案と既存schema/OpenAPI/DDLの重点照合。03/09/11/19/20等の既存規範を参照した。100文書の全節レビューは未実施。

## 指摘と対応
| ID | 対象 | 問題 | 対応 | 状態 |
|---|---|---|---|---|
| XREV-001 | 20,33–36,combination-api-detail | GET query名がsnapshot/profileとsnapshotId/profileIdで混在 | 既存OpenAPIのsnapshot/profileを追加APIでも使用。応答と内部型はsnapshotId/profileId | aligned_design |
| XREV-002 | 20,36,combination-api-detail | 書込baseSnapshotIdとexpectedSnapshotIdが混在 | APIはexpectedSnapshotId/profileId、追加操作はexpectedRevision、保存済みdraftのbaseSnapshotIdは由来情報 | aligned_design |
| XREV-003 | 20,35,combination-api-detail | 一覧500と200・UI100の上限が混在 | 既存API最大500を維持、組合せ追加API最大200、初期要求100、列挙batchは別上限200案 | aligned_design |
| XREV-004 | 03,78 | 次/前のF8とF4が競合 | 03を維持しF8/Shift+F8。衝突時設定変更可 | aligned_design |
| XREV-005 | 03,77 | divider double-clickの50:50と45:55復帰が競合 | 03の均等を維持、初期値45:55とは区別 | aligned_design |
| XREV-006 | 33,34,35,36 | 禁止・到達不能・適用外をDT-07で混同 | DT-07は承認済み除外のみ。禁止刺激への拒否期待を維持 | aligned_design |
| XREV-007 | 33 §10 | 単一の明示期待をdefinedとする規則がundefined/unknownを巻き込む | expectation kindとspecificationStateを区別。明示undefinedはレビュー済み根拠が必要、unknownは未判定 | aligned_design |
| XREV-008 | 34 §10/12 | 型名・field・after/during・step参照が二重定義 | 実装契約レビューで一つの型に統一。step ID、初期条件、時点、instanceとprofileを明示。afterはbeforeの逆向き表示候補 | open_contract |
| XREV-009 | 35 §9/10,11 | M2有限列挙とM3/M4自動抽出・探索の試験境界が不明 | 段階対応表を作成。高次手動登録と自動探索を分離 | aligned_design |
| XREV-010 | 36 §2/8,19 | GapRecordの埋込履歴とReview正本が競合し得る | 履歴から導出する状態と承認正本の統一、正式schema/書込契約レビュー待ち | open_contract |
| XREV-011 | 24,implementation-readiness-backlog | GAP-01〜10が検証診断と監査IDで重複 | 監査側を名前空間 readiness:GAP-xx として扱い、診断IDとして使用禁止 | aligned_design |
| XREV-012 | README,specification-backlog | 詳細化後もREADME v0.17、41〜100が初稿表示 | v0.25へ表示更新、詳細設計案と確定を区別 | aligned_design |
| XREV-013 | 03,77 | 狭幅時の明示単pane切替が後続扱い | 03のMUSTを維持。360px×2が収まらない場合の明示切替はMVPに必要 | aligned_design |
| XREV-014 | 33 §10,19 | reviewStateが入力値のまま承認済みと扱われる懸念 | 有効なReviewから導出、入力の自己申告だけで承認しない。拡張型とReview対象の正式契約は未確定 | open_contract |
| XREV-015 | 34 §12,35 §4 | 期待変更をcase IDへ含めるか、意味IDの保持範囲が曖昧 | 条件・動作・観測対象/時点をidentity、期待値と根拠は評価digest候補。具体canonical vectorはREV-02で確定 | open_contract |

aligned_designは文書の整合修正または本書での解釈統一であり、実装合格・人承認を意味しない。open_contractは正式機械契約前に解決する。監査GAPは readiness:GAP-xx と表記し24の製品診断GAP-xxと分離する。既存台帳のIDを破壊的に改名しない。

## 受入の段階対応（REV-04の部分案）
|DEV|M2必須候補|後続・注記|
|---|---|---|
|019|DT-AT-01〜08、DT-D01〜08、EXP-AT-03/04/05/08/09/10の有限手動範囲、EXP-D02〜07の決定論的列挙範囲|EXP-AT-01の三つ組自動生成、EXP-D01全骨格自動化はM3案。M2では未展開範囲表示と手動登録を確認。EXP-AT-06はM3、AI停止/抽出のEXP-AT-02/07はM4。|
|020|OPC-AT-01/02/05/06/07/08/10/11、OPC-D01〜08、GREV-AT-01〜07、GREV-D01〜07|OPC-AT-03はM5、04はM3/M5、09はM3。OPC-D03は異domain same_edgeの誤登録拒否のみM2。OPC-D06は高次手動登録。|
|017|上記M2の実ブラウザ・安全・性能、AT-001〜027/030の対象範囲|AT-028 M4、AT-029 M3。|

EXP-D02の120対象は手動有限列挙の停止試験としAI実行を要求しない。EXP-D05は任意精度の分母計算のみで巨大空間の全列挙を要求しない。正式なDEV/受入全対応は未完了。

## 次の正式契約作業
1. 33〜36の二重型定義を統一し、ID/局所ID/参照/承認/期待種別/時系列の不変条件を決める。
2. 既存10 kindのschema v1を破壊せず追加型の機械schema案と正常/異常fixtureを作成。Review対象、Gap状態導出、write競合を確定する。
3. OpenAPIとDDLの版、移行、cursor、永続queue、エラーを同期。形式検査とCoreの意味検査を分離。
4. 同期FIFOの24行と時系列に独立oracleレビューを行い、実行runnerで確認。既存仮期待値を実績にしない。

[文書棚卸し台帳](../tests/contracts/specification-review-inventory.json) は基準版の100文書のGit blob SHAを記録。focused_review_partialも逐条完了ではない。

## v0.26 対応状況
XREV-008/010/014/015は[具体契約案](combination-record-contract.md)を登録。状態を design_candidate とし、承認・正式統合・意味検査・完全なcanonical vectorが終わるまでclosedにしない。GET /operationsの残存query表記を修正。
