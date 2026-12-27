# M2 組合せ検証の統合レビュー v0.92（確定候補）
基準: `7794e275acccb62e94406dcdbbaa3fbe88060471`。対象は DEV-019/020 と、既存の左右比較に接続する最小経路。既存の公開 Schema v1・OpenAPI・SQLite 索引正本・実装順は変更しない。新規の検査機能ではなく、すでに書かれた候補間の矛盾を整理する。

## 1. 受入境界
[機械可読対応表](../../tests/contracts/m2-combination-acceptance-map.json) は DT/OPC/EXP/GREV の36項目を原文IDのまま収録。M2候補31、後続5。関連する詳細受入 ID やブラウザ E2E は置き換えない。対象候補やケースが存在することを実行済みという意味にしない。
- M2 では同期 FIFO の手動カタログ、真理値表、ペア、3動作の手動シナリオ、有限候補の列挙と中断再開を対象とする。三つ組の件数計算と人が登録したシナリオ表示は含むが、自動的に時系列や資源条件を生成し全域を探索する機能は含めない。
- EXP-AT-07 の M2 部分は、既知の対象原文・取り込み漏れ・未調査範囲を手動台帳に残し完了にしないこと。AI による抽出再開と50件停止耐性は M4。EXP-AT-10 は M2 有限列挙の独立作業を止めないこと。M3 ソルバーや異クロック自動解決、AXI/NoC/L2 の実 fixture は後続。
- DT-07 の対象外、禁止された刺激、到達不能は独立。禁止刺激に対する拒否の期待が定義されていれば検証対象。空欄、literal 0/false、undefined、unknown、実測 X/Z を相互変換しない。

## 2. MVP 縦断の接続
|ユーザー操作|入力/型|候補 HTTP|永続化と受入|
|---|---|---|---|
|決定表から条件・期待を選び、原文と RTL を比較|DecisionTable と派生 DecisionCase/Cell|GET decision-tables、cases、cases/{caseId}|派生索引。snapshot/profile 一致時だけ選択に反映。DT-AT-01/04/05|
|同時・前後・重複・介入を比較し、pre/sample/post を読む|OperationDefinition、InteractionCase・Occurrence|GET operations、interaction-cases、interaction-matrix|派生索引。方向、別 occurrence、phase を保持。OPC-AT-01/02/05/08|
|手動カタログを閲覧し、有限列挙を中断・再開|カタログ4 kind、ExplorationPlan/Run|GET combination/catalog、exploration-plans/{id}、POST actions|カタログは索引表示、再開は作業DB。対象の分母と実行予算は独立。EXP-AT-04/05/10|
|不足と根拠を照合し、原文を変えず修正案を出す|GapRecord、既存 Proposal、review/evidence 参照|GET gaps・gaps/{id}、POST actions・combination/proposals|draft の正本公開と派生索引を分離。初回承認、競合、旧版、再検証を別扱い。GREV-AT-01/03/04/06|

[API・永続化契約](combination-api-storage-contract.md) の候補 OpenAPI は既存13パスを変更せず追加14パス（カタログを含む）。採用候補として読み取りカタログを M2 に紐付ける。そこでの `CaseAssessment` は表示用であり、閲覧だけで承認や実測 PASS を生成しない。読み取り scope は `snapshot/profile`、応答は `snapshotId/profileId`。決定表の候補 endpoint のページ上限200を既存汎用 API の上限に流用しない。比較ペインは両側で同一 scope を初期値とし、異版比較時は左右に版を表示。古い selection token の応答では現在のハイライトを変更しない。

## 3. M2 書込・復旧の共通案（XREV2-003/004/005）
- ファイルと SQLite を単一 transaction で同時 commit したとは扱わない。原文は変えず提案・承認記録の候補世代を別に作る。まず永続 intent に `project/requestId/actor/action/requestDigest/baseHead/newGeneration` を記録し、候補世代のファイルと manifest digest を検証する。世代は immutable。パス越境と不完全世代を公開しない。
- 読者が読む単一の project head を、永続化した候補世代に CAS で切り替えるのを公開点とする。同一プロジェクトの公開・復旧は単一 writer lease で直列化。書込成功応答に必要な世代・revision は intent から復元可能にし、配信用索引が遅れている場合は未索引を明示する（論理状態 `index_pending`。正式 HTTP 応答型は未確定）。Windows/Linux の durability、同期と原子的 head 切替は DEV-001 の採用条件であり未検証。
- 再起動時、head が base のままなら未公開 intent を検証して安全に再開／破棄する。head が当該世代なら採用結果を再構築し、再送に同一結果を返す。別 head なら上書きせず競合・要復旧とする。公開後の索引失敗は head を巻き戻さず同一世代を再索引。intent が解決するまでは次の正本公開を受け付けない。
- 同じ `requestId` はプロジェクト内一意。再送は本人・操作・同一 digest と現行認可を照合し、その場合だけ既存結果を返す。別の本人に保存応答を返さない。認可済みでも異 action/digest の再使用は競合。未認可は既存内容を開示しない。
- pause/resume は同じ snapshot・profile・plan revision かつ未消費予算内のみ。cancel/stale の run は resume 不可。予算増加は新 plan revision。古い run/lease の遅延結果は採用しない。索引の復旧と探索 run の resume は別操作。

## 4. 次の閉鎖条件
1. 本文・対応表と候補 Schema/OpenAPI/DDL を独立レビューし、採用名・型・状態の変換表に承認を付ける（REV-02A/B）。承認前に正式ファイルへは移さない。
2. DEV-001 で OS 別の parser/span・loopback・公開失敗時の原子性を検証する。停止位置を intent 前／公開前／公開後／索引前に固定した正常・異常対照を必要とする。公開前成功禁止、公開後再送が二重公開しないこと、認可失効時に保存応答を出さないことを確認する。[復旧・再送の固定分岐11件](../../tests/contracts/m2-publication-recovery-vectors.json)は候補判定であり、実 OS 上の障害注入の代替ではない。
3. 既存同期 FIFO の Full で同時 read/write（write 拒否、read のみ、8→7）と、次 edge の write（7→8）を同一 profile で比較する。別 snapshot の結果の混入を拒否し、checker 欠落を未実行のまま表示。M2縦断の実ブラウザ／RTL 試験は未実行。
4. [横断 inventory](../../tests/contracts/specification-review-inventory-v092.json) の metadata 取得を節レビュー完了と見なさない。旧台帳は保存し、版が変わった節と既存未閉鎖指摘を優先する。製品仕様承認・リリース判定は別。
