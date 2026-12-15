# 46 ECC・Parity・RAS v0.12

## 1. 範囲・優先度
P1。37〜40を補完する後続拡張。既存MVPの実装順序とschema v1は変更しない。

## 2. データ契約
型候補: Protection, ErrorClass, Recovery, FaultInjection。全レコードはstable ID、snapshot、profile、instance scope、原文anchor、承認状態を持つ。仕様意図・RTL抽出・検証計画・実行証跡は別レコード。未定義と0、対象外と未判定を区別する。

## 3. 機能要求
保護範囲、符号方式、訂正能力、検出不能範囲、syndrome、scrub、poison、通知、回復を明示。

## 4. 解析・組合せ探索
入力契約の型と参照を検査し、条件・動作・資源・時間の分割を33〜35の探索計画へ登録する。適用性、到達性、期待定義、検証義務、実行証跡を独立評価。未対応条件はunknown、根拠のない除外は禁止。変更時は10に従い依存する結果をstaleにする。

## 5. Workbench
bit位置・注入条件・期待結果・実行証跡を比較。 共通左右比較を利用し、選択対象ID、原文位置、profile、snapshotを同期。欠落根拠は明示し、発光表現なし。診断から36のレビューへ移動できること。

## 6. API・連携
20のsnapshot付き読み取り契約を再利用。拡張型の正式schema、endpoint、CLIは実装前に契約レビューで確定。AIは候補のみ登録し、正本変更には承認を要求する。

## 7. 評価fixture・受入
SECDEDを採用した仮構成で1bit訂正と2bit検出を区別し、3bit以上を保証しない。 評価用の仮仕様であり製品実行結果ではない。
- 46-AT-01: 正常条件と境界条件の期待を独立oracleで比較。
- 46-AT-02: 上記の不足・競合を故障注入で検出し、根拠を表示。
- 46-AT-03: 未定義・未判定・対象外を混同しない。
- 46-AT-04: GUIから原文とRTL/検証パタンへ双方向移動。
- 46-AT-05: profileまたはsnapshot変更後に旧証跡を現行合格としない。

## 8. 未決事項
具体的なschema/API、fixture実ファイル、性能予算、実装試験は未確定。P0は詳細化優先度でありMVPへの自動追加ではない。

## 9. 詳細実装契約 v0.22（後続拡張案）
### 9.1 データ型
Protection {protectedRefs,codeKind,dataBits,checkBits,guaranteedDetection,guaranteedCorrection,layoutRef}; FaultInjection {targetRef,bitPositions,eventRef,kind,seed}; ErrorClass {syndromeClass,classification,correctionRule,poisonPolicy,notificationRule,recoveryRule}。
共通ID、snapshot/profile、instance、原文anchorは89/19に従う。
### 9.2 解析規則
保護範囲と注入点（格納前/後、data/check bit）、誤り重みを検査。訂正、検出、通知、データ返却、scrub書戻しを別期待。SECDED等は明示保証範囲内のみ。syndromeと分類の対応を照合。3bit以上を一般保証しない。retry/poison/IRQ連携を別規則にする。
Coreで判定しUIで重複実装しない。根拠不足はunknown。
### 9.3 組合せ探索
0/1/2/3以上bit、data/check bit、read/write、scrub×同一line write、reset/電源復帰、通知mask。
33〜35に登録、09の義務へ対応付ける。未探索と対象外を区別。
### 9.4 GUI・連携
注入bit・期待訂正値・syndrome分類・通知・ログの比較。正常対照と故障注入を分離。
20の版固定APIと共通Viewerを使用。正式型/APIは別レビュー。
### 9.5 受入（仮fixture、未実行）
- RAS-D01: 仮SECDED 1bit訂正。
- RAS-D02: 仮SECDED 2bit検出。
- RAS-D03: 3bit以上保証外。
- RAS-D04: scrub×write優先未定義。
- RAS-D05: 注入点/観測点の不一致。
