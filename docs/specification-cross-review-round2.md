# 横断レビュー第2回 v0.89 — 統合仕様確定への移行
状態: 部分レビュー。docs直下172項目（mockupsディレクトリ1、Markdown 171）を一覧確認。100番号章と拡張候補群を確認対象とする。今回本文を確認したのは05、11、combination-api-storage、combination-identity-review、旧round1、readiness backlog、extended roadmap。直前に登録したEXT-153〜155の契約も比較対象。全171文書の逐条レビュー、現行機械schema/API/DDL、実装treeの再監査は未実施。旧監査結果を現在の実装状況と断定しない。

## 1. 規範の優先順位案
既存01〜32の承認済み規範と11のMVP範囲を維持。33〜100の追加詳細とEXT-101〜155は正式統合前の候補。候補の新しい版番号だけで既存規範を上書きしない。機械契約と文章規範が衝突したら実装を止め、差分・影響・承認を記録。旧XREV-008/010/014/015はdesign_candidateのまま引継ぎ、解決済みとしない。

## 2. 今回の指摘台帳
|ID|優先度|対象|指摘・根拠|解決案|状態|
|---|---|---|---|---|---|
|XREV2-001|P0|05 §1/7,11 §7,round1|M2追加受入は参照と部分案で、全IDの確定表がない|DEV/REM/AT対応を一元化|open|
|XREV2-002|P0|11 §6,readiness|parser/backend/配布の決定証跡が旧台帳では未決|現行tree再確認後DEV-001スパイク|verify_current|
|XREV2-003|P0|combination-api-storage §2,EXT-154 §5|sidecarとDBの原子性は単一DB transactionでは保証不可。outboxだけでも外部FSとの整合は未確定|intent/世代公開/復旧の共通状態機械|open|
|XREV2-004|P0|combination-api-storage §2,EXT-154 §4|requestIdのproject一意とactor/action束縛の表現が異なる|project一意を維持し認可・action・digestを再送照合|candidate|
|XREV2-005|P0|combination-api-storage §4,EXT-155 §12|予算増加は新plan、cancel後再開不可という既存規約をaudit resumeで明示していない|共通run遷移表、auditは既存制約を継承|candidate|
|XREV2-006|P0|combination-identity-review §1/2,EXT-155 §3|DecisionCase大文字hash、InteractionCase小文字hash、AuditItem canonical hashの名前空間・射影が別|ID種別別canonical vector、既存IDを改名しない|open|
|XREV2-007|P0|EXT-153 §4,EXT-155 §9|レビュー義務の状態と監査itemの状態は粒度が異なり、同じPASS率に集約できない|義務/検査/証跡/承認の別集計と変換契約|open|
|XREV2-008|P0|EXT-153 §4,EXT-155 §9|freshness独立軸とstale集計の排他性が不明確|現行判定と旧判定を分け、staleは現行PASSに加えない|candidate|
|XREV2-009|P0|EXT-155 §9,EXT-153 §4|監査完了とレビュー完了の用語が異なる|execution/assessment/review/conformanceの独立軸|candidate|
|XREV2-010|P0|05 §6,EXT-155 §9|scoped_conformantを製品signoffと誤認する危険|UI/CLI/reportにscopeと非signoffを明記|candidate|
|XREV2-011|P1|EXT-153 §8,EXT-154 §8|出力・履歴・snapshotのpinと保持期限の競合|参照所有者、解除条件、容量不足時保護を統合|open|
|XREV2-012|P1|EXT-154 §8,18章既存規約|hash chainと本人性は別。共有認証・署名は未確定|ローカル記録を認証済み監査と称さない|candidate|
|XREV2-013|P1|EXT-153〜155 API候補,combination-api-storage §1|論理操作名とHTTP path/envelope/エラーの正式対応なし|API統合台帳で確定|open|
|XREV2-014|P1|EXT-153〜155 DB候補,combination-api-storage §3/4|派生索引・永続作業DB・正本の配置未確定|DB所有権表、再構築可否、migrationを定義|open|
|XREV2-015|P1|05 §4,EXT-153〜155性能|10万行/100万event/10万itemは異なるfixture、warm条件も異なる|性能測定契約を統一し個別目標維持|open|
|XREV2-016|P0|round1/readiness/roadmap|旧100文書inventoryから拡張後の棚卸しへ未更新|全ファイルblob SHA付き台帳を作成|open|
|XREV2-017|P0|round1 XREV-008/010/014/015|候補型はあるが正式統合・承認が未完と記載|旧IDを引継ぎ閉鎖証拠を要求|open|
|XREV2-018|P1|EXT-155 §7,11 §5|AI独立レビューはM4、MVP必須化不可|M0〜M2は決定論的手動範囲を維持|candidate|
指摘は本文比較で見つけた契約不足・潜在衝突であり、実装不具合の再現結果ではない。candidateは解決提案、openは未決、verify_currentは現行証拠待ち。閉鎖0件。

## 3. 統合時の共通不変条件
- snapshot/profile/instance/版を固定。旧原文に現行行番号を適用しない。
- 適用性、到達性、仕様定義、検査判定、実行状態、鮮度、承認を独立に保持。
- 分母未知はnull、空集合は根拠付きNA以外成功不可。巨大件数は任意精度文字列。
- AI候補、コメント解決、リンク承認、DUT PASS、signoffを混同しない。
- 正本、派生索引、永続作業DB、外部artifactの所有者を分離。
- GETのsnapshot/profile、応答snapshotId/profileId、書込expectedSnapshotId/expectedRevision/requestIdを既存規約に従って統一する候補。
- 予算超過・未解析・未探索を隠さない。性能目標のため検査を省略しない。

## 4. 全文監査の作業単位
R2-A 01〜32基礎規範、R2-B 33〜36組合せ、R2-C 37〜66半導体・検証、R2-D 67〜88 GUI/AI、R2-E 89〜100 IR/運用、R2-F EXT-101〜135意味・探索、R2-G EXT-136〜155ハーネス・高速化・運用、R2-H 横断補助文書・機械契約・fixture。
各文書のpath/blob SHA/section/要求ID/規範性/段階/関連型/API/DB/受入ID/レビュー状態を台帳化。未レビュー節を残す。機械検査はリンク切れ、ID重複、未定義enum、schema参照、API/DDL対応、依存循環を対象。意味矛盾は人/独立レビュー。ファイル数と完了率を混同しない。

## 5. 統合ロードマップ候補
v0.89 横断レビュー継続・指摘台帳
v0.90 データ型・状態・ID・canonical vector統合
v0.91 API/OpenAPI/エラー・cursor・CAS統合
v0.92 DB/DDL/移行/復旧契約統合
v0.93 GUI共通コンポーネント・画面遷移
v0.94 parser/solver/backend技術スパイク・選定
v0.95 独立oracle/fixture/runner
v0.96 性能測定契約
v0.97 DEV/REM/AT依存・実装順
v0.98 Codex/Claude実装指示
v0.99 実装準備ゲート
v1.00 正式仕様（承認条件成立時のみ）
版番号は作業候補であり日程・完成保証ではない。MVP M0〜M2を先行しM3〜M5を混入させない。

## 6. 閉鎖条件
各指摘に対象blob/節、修正差分、影響先、機械契約、受入ID、実行証跡（必要な場合）、独立レビュー、承認を紐付ける。P0未決のまま正式契約を確定しない。今回既存文書・schema/API/DDLは変更していない。次回はMVPデータモデルと状態軸の統合候補を優先し、全節レビューは並行して継続する。

## v0.92 追跡
[XREV2-016の基準blob台帳](../tests/contracts/specification-review-inventory-v092.json)を追加。XREV2-001の[適用候補表と統合仕様](m2-combination-integration-review.md)を追加。003/004/005の共通案を同仕様に記載。節単位確認、承認、復旧の実証が未完了のため、閉鎖扱いにはしない。上記の旧版番号の列挙は提案時点の履歴であり、以後の変更を示さない。

基準台帳との差分は `python tools/spec_review_queue.py` で取得できる。`--path` で対象を絞り、`--output` でローカルに保存する。Markdown は見出し階層と本文のハッシュから変更・追加・削除・曖昧を抽出し、旧版と現行の行範囲を示す。その他の契約ファイルはファイル単位で通知する。改行差は正規化し、重複見出しは自動対応しない。未追跡ファイルと人による節レビュー・承認はこの差分に含まれない。
