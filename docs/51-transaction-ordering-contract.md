# 51 Transaction・Ordering v0.12

## 1. 範囲・優先度
P0。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Transaction, Identity, OrderingRule, Completion。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
受付、完了、ID scope、outstanding、順序制約、retry、abort、重複応答、reset時の処理を記述。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
ID別timelineと仕様、monitor、scoreboardを比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
異ID逆順応答と同ID順序違反を規約に従い区別。 評価用の仮仕様であり製品実行結果ではない。
- 51-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 51-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 51-AT-03: 未定義・未判定・対象外を混同しない。
- 51-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 51-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
TransactionContract {identityScope,requestEvent,acceptEvent,completionEvent,responseEvent,orderingRules,outstandingLimit,retryRule,abortRule,resetRule}; OrderingRule {scope,relation,exceptions,sourceAnchors}; TransactionInstance {transactionKey,epoch,acceptSequence,events,status}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
ID再利用をepoch/受付順で区別。acceptで未完了集合に追加、規定completion/responseで対応付け。余分/重複/欠落応答、同ID順序違反、合法異ID逆順を独立判定。retryの同一性を明記。reset flush/保持/再送未記述はunknown。outstanding測定時点と同時accept/completeの扱いを定義。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
同ID/異ID、複数in-flight、accept×complete、retry×応答、reset×stall、timeout、順序逆転。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
ID別timeline、未完了集合、順序規則とscoreboard/monitor比較。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- ORD-D01: 仮同ID順序保証で逆順違反。
- ORD-D02: 仮異ID順序自由で逆順合法。
- ORD-D03: 重複応答検出。
- ORD-D04: reset flush後の旧応答規約確認。
- ORD-D05: 完了境界outstanding更新。
