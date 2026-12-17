# v0.99k 独立Oracle・期待値比較エンジン（候補）

前提: [実行証跡Manifest](contract-execution-manifest-contract.md)、[IP別Oracle](ip-independent-oracle-contract.md)。既存正式契約を変更しない。

## 1. 判定
PASS=定義済み期待値と実測一致、FAIL=不一致、UNKNOWN=観測不足、NOT_RUN=未実行、ERROR=比較異常、NOT_APPLICABLE=承認済み対象外。SPEC_GAP（期待動作未定義）、SPEC_CONFLICT（仕様矛盾）はUNKNOWNの詳細診断とする。既存上位判定への変換は別途正式承認する。期待値をAIで補完してPASSにしない。

## 2. 比較演算子
| 演算子 | 契約 |
|---|---|
| EXACT_BITS | 同幅の2値bit列完全一致 |
| MASKED_BITS | 明示maskの1位置のみ比較、全0は対象外候補でPASS不可 |
| FOUR_STATE | 0/1/X/Zを文字通り比較、Xをwildcardとしない |
| SIGNED_EQ | 明示幅の2の補数整数比較 |
| UNSIGNED_EQ | 明示幅の非負整数比較 |
| RANGE | 明示した開閉境界内 |
| ABS_TOLERANCE | abs(actual-expected)<=absTol |
| REL_TOLERANCE | abs(actual-expected)<=relTol*abs(expected)、期待値0は明示絶対誤差規則が必要 |
| ULP_TOLERANCE | 指定浮動小数点形式の表現距離、NaN/Inf/符号付き0の規則を明示 |
| CYCLE_EXACT | 指定domain/edge/phase/cycleで一致 |
| CYCLE_WINDOW | 明示した閉区間内で成立 |
| ORDERED_SEQUENCE | 順序・件数一致 |
| UNORDERED_SET | 一意集合一致、重複は別診断 |
| MULTISET | 各要素の出現数一致 |
| TRANSACTION_ID | domain/channel/epoch/id/occurrenceで照合 |
| STABILITY | 指定期間の全必須観測点で値保持 |
| NO_EVENT | 完全な観測期間中に禁止イベントなし |

暗黙の幅・符号変換、X/Z無視、丸めは禁止。幅不一致は比較契約異常、同幅値不一致はFAIL。数値は任意精度整数または明示した浮動小数点形式を用い、許容誤差は非負。観測欠落をNO_EVENTのPASSにしない。

## 3. Oracle独立性
O0 DUT出力由来（独立性なし）、O1 RTL抽出（補助）、O2 仕様からAI生成（未承認候補）、O3 仕様から独立作成・レビュー済み、O4 独立モデルと固定期待値の相互確認。O3/O4も適用範囲・証跡・承認の検査が必要。DUT結果から期待値を再生成して同じ試行をPASSに変更しない。期待値版は実行前に固定する。

## 4. 時系列・Transaction
domain、edge、phase、cycle、reset epoch、観測時間単位を記録。Valid/Readyの成立点を契約で固定し、backpressure中の未成立を完了に数えない。異なるdomainのcycle番号を直接比較しない。共通時間軸またはイベント因果関係を使う。Clock Gating中の観測義務、reset中断、可変latency、out-of-order許可範囲、timeout、観測終了時未完了を明示する。同一ID再利用はepoch/occurrenceで区別する。

## 5. データ・処理契約
OracleDefinition候補: oracleId, version, requirementRefs, sourceAnchors, independenceLevel, operator, operandType, parameters, observationScope, approvalRef, digest。
CaseResult候補: caseId, attemptId, oracleDigest, expectedRef, actualRef, verdict, diagnosticCodes, mismatchLocations, scopeRef, evidenceDigest。
処理順: 参照・版・証跡照合→型検査→観測完全性検査→比較→差分生成→判定保存。観測済み不一致は欠落が共存しても保持し、完全性を別軸表示。exit 0だけでPASSにしない。比較結果はimmutable attemptに紐付ける。

## 6. 仕様漏れ検出とGUI
Reset/Write同時、FIFO Full時Push/Pop、overflow、最大latency、禁止状態、同一address同時アクセス、ECC訂正不能、reset初期値の未定義をSPEC_GAP候補として登録。矛盾はSPEC_CONFLICT。原文anchorと適用条件を保持し、人の承認前に仕様を自動変更しない。仕様変更後は関連oracleとcaseをstaleとして再評価する。
Workbenchの左右比較・関連線を維持し、右/下ドックに期待値、実測値、差分bit、cycle、transaction、原文、証跡を表示。AI説明は別レコード。

## 7. 受入試験計画
| 分類 | 目標件数 |
|---|---:|
| 幅・符号 | 12 |
| X/Z・mask | 12 |
| 数値・誤差 | 16 |
| clock・時系列 | 20 |
| Transaction | 20 |
| 独立性 | 10 |
| 仕様漏れ・矛盾 | 16 |
| 異常処理・証跡 | 14 |
| 合計 | 120 |

120件は設計目標であり固定vector作成済み件数ではない。候補Schema、固定vector、参照比較器、独立レビュー、実行試験は未完了。正式Schema/API/DDL、製品受入、G0〜G7は非変更。正式凍結不可。
