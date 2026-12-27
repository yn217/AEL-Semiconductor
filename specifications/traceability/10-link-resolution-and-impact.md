# 10 関連付け解決・変更影響・レビュー詳細 v0.2

## 1. リンクの作成方法
1. 手動: 仕様の原文範囲とRTL/検証の範囲を左右で選択し関係を指定。
2. 既存タグ: 既存のREQ IDやコメントラベルから候補を抽出（タグだけで正しさを保証しない）。
3. 構造: SystemVerilog ASTのsymbol、nodeKind、階層、信号参照を抽出。
4. AI候補: 仕様と対象コード/検証の根拠範囲、関係、理由を提示。
いずれも既存の承認なしにapprovedへ遷移しない。既存リンクは同一内容・一意解決・同一適用条件のときに限り位置更新可能。

## 2. 半導体向けアンカー
|アンカー対象|必要な識別情報|
|---|---|
|module/interface/package/class|修飾名、定義元、構文kind|
|port/parameter/signal|親scope、宣言ID、型、profile|
|assign|親scope、LHS参照、構文fingerprint|
|always_ff/always_comb|親scope、名前付きblockまたは構文fingerprint|
|if/case/条件式|親AST path、branch、式のfingerprint|
|instance/generate|definition、elaborated path、profile|
|SVA|property/sequence/assert label、clock/disable条件|
|UVM|class、method、sequence、call/statement span|
|coverage|covergroup、coverpoint、bin/cross|
MVPはmodule、signal、assign、always、if、SVAの構文範囲を最低対象。UVM、elaborated instanceはM3。名前のない構文は単純な出現順だけに依存しない。曖昧な場合は手動確認。

## 3. Resolver
入力: 現snapshot、profile、anchor ID、旧版メタデータ。出力: resolution status、候補、各根拠、resolved spans、diagnostics、semantic status（parsed/elaborated/unsupported）。
優先順位: 明示ラベル一意一致→修飾symbol/nodeKindとfingerprint一致→移動候補→変更候補。完全一致でも複製があれば曖昧。指紋は構文tokenの正規化（空白・通常コメント除外、演算子・定数・識別子・属性・directiveは保持）をバージョン管理。構文上の意味変更を同一と判断するような正規化は禁止。
行番号はキャッシュのみ。親scopeや意味に関わるprofile差分で指紋が同じでもレビューが必要な場合がある。解析エラーでは旧snapshotの範囲を現行範囲に見せない。
複数spanの1リンクはすべて必須とし、一部欠損ならpartial表示、充足率には含めない。各spanに role、順序、根拠、原文位置。将来optional spanを導入する場合は明示schema変更。

## 4. 変更影響
起点: spec text/acceptance、RTL AST、interface/parameter、pattern stimulus/expectation、SVA/checker、build profile、evidence manifest、trace review。
直接変更（内容hash差分）、依存変更（include/package/parameter等）、逆引き関連、間接依存を別分類。出力は変更対象、before/after snapshot、affected ID、relation path、理由、確定/候補、必要アクション。
|変更例|影響|
|---|---|
|RTL先頭コメント挿入|位置更新、内容同一ならリンク承認維持|
|wr_accept条件変更|実装リンクstale、関連要求とcheckpointの再確認|
|仕様のFull優先方針変更|該当RTL/SVA/パタンの再レビュー、旧証跡stale|
|パタン刺激だけ変更|該当パタンの実装・結果再確認|
|DEPTH構成変更|対象profileの評価幅、構成依存パタンと証跡|
|削除したRTL構文|missing、代替候補を提示|
依存が不明なら「影響なし」と断定せず保守的に要確認。探索はvisited集合、hop制限、打切りの有無を表示。全件を返せない場合はページングし、部分結果を完全集合と見せない。

## 5. レビューの単位と状態
レビュー対象はlink ID + from revision/content digest + to anchor digest + profile digest + relation + role + rationale。状態: proposed -> approved/rejected、approved -> stale（意味または適用条件変更）、stale -> proposed/approved/rejected（明示再確認）。過去履歴はappend-only論理モデル。削除はtombstone、IDを再利用しない。
承認者、日時、変更理由、参照snapshot、根拠、判定scopeを保持。要求全体のレビューとリンクのレビューを別扱い。権限のないローカルユーザーやAIプロセスによる編集を完全に防ぐ仕組みではないため、CIで承認差分を確認し、共有運用では別認証設計が必要。

## 6. Workbenchでのレビュー
変更前/後の原文またはコード比較、関連仕様/パタンへのジャンプ、変更前の承認根拠を提示。左右が別revisionの場合は明示バッジ。承認ボタンは両側のsnapshot、範囲、理由が一致しているときのみ有効。再アンカー時は旧範囲と新候補、類似理由、変更差分を表示。自動候補が多数なら候補を選択しない状態を初期値とする。
レビューキューは severity、状態、IP、要求、変更日、担当で絞込み。候補の一括採用はMVP外。チェック結果のエクスポートで未処理件数、分母、対象snapshotを明示。

## 7. 受入基準
TR-AT-01: 同一式が異なるmoduleに存在しても親scopeにより誤リンクしない。
TR-AT-02: 同じmodule内で識別不能な同一式を複製するとambiguous。
TR-AT-03: 一つの複数spanリンクで1span削除時にpartial/missingを表示。
TR-AT-04: コメント・空白変更と演算子/定数変更を区別。
TR-AT-05: 仕様変更→該当RTL/パタン/旧証跡の影響を理由とともに示す。
TR-AT-06: 旧snapshotでの承認は競合として拒否。旧承認履歴を維持。
TR-AT-07: 間接関係やAI候補を直接承認済みと誤表示しない。

## v0.30 評価Digest・変更影響
[詳細契約](../combination-analysis/combination-digest-impact-contract.md) を追加。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。
## 旧原文を使った範囲の再探索

範囲アンカーの旧原文を用意し、次のコマンドで現行原文の一致候補を確認できる。

```powershell
python sael.py --project examples/sync_fifo --format json relocate-anchor ANC-SPEC-002 --baseline examples/sync_fifo/specs/fifo.md
```

旧原文の内容ハッシュと対象範囲のハッシュを照合する。改行を正規化し、
Unicode の文字位置で一致範囲を返す。複数一致は ambiguous、該当なしは missing。
最大16候補で打ち切り、truncated を表示する。コメント内の一致も候補に含むため、
原文の文脈を確認する。アンカー、承認、正本は変更しない。終了コードは一意候補で0、
複数または欠落で1、入力エラーで2。

Workbench の関連付けレビューでは、未解決の範囲から保持済み旧原文を使って同じ探索を実行できる。
旧原文がない場合は CLI に旧ファイルを指定する。比較ビューへ候補を開いて確認する。
LF と CRLF の識別子は、保持時に照合可能な参照として保存する。
旧版を保持する前に失った原文は復元できない。候補表示で承認や正本は更新しない。

実装 Trace の候補は、未解決範囲ごとに選択して範囲修正案へ移せる。
既存の範囲順序と役割を引き継ぐ。登録 Artifact の contentHash が旧版のままの場合、
保存操作を停止する。登録メタデータを現行原文に合わせて Git レビューし、
Workbench を再読み込みしてから草案を作成する。旧 Trace は保持する。

Workbench の旧原文探索結果から登録更新をプレビューし、理由と確認を指定して更新できます。
更新後は画面を再読み込みします。範囲候補の選択と Trace のレビューは別途必要です。

### 原文変更後の Artifact 登録更新

旧原文による再配置候補を確認した後、`refresh-artifact` で登録ハッシュを更新できます。

```powershell
python sael.py --project <project> --format json refresh-artifact ART-RTL --reason "原文変更を確認"
python sael.py --project <project> --format json refresh-artifact ART-RTL --reason "原文変更を確認" --apply <planDigest>
```

プレビューと同じ理由・版・内容の場合に限り、単独の Artifact 登録を改版します。原文は変更しません。文書変換由来の登録と bundle は対象外です。旧メタデータと更新理由はローカルキャッシュに保存されます。更新後も既存アンカーの確認と関連付けの再レビューが必要です。共有履歴には登録差分を Git で確認して記録してください。
