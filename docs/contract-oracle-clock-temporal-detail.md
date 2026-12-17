# v0.99k.3 クロック・非同期時系列比較（候補）
[基本比較契約](contract-independent-oracle-comparison.md)の詳細化。実RTLの期待値は仕様から独立に確定し、DUT観測から生成しない。
## 時刻と観測
Event={domainId,epoch,edgeIndex,edgeKind,phase,timeTicks,signalId,value,sequenceId}。timeTicksは整数文字列、単位はrun固定の有理数秒。edgeIndexはdomain/epoch/edgeKind内の観測edgeの0起点番号。phaseはPRE_EDGE/POST_SETTLEDを明示、SVA samplingとNBA後を混同しない。観測不能はUNKNOWN。時間順序は整数比較、同時刻の別domainに暗黙順序を付けない。
## 比較
CYCLE_EXACT: 同一domain/epoch/edgeKindの観測差が指定値に一致。CYCLE_WINDOW: inclusive min/max、負値・逆転はERROR。異domainのcycle差はERROR、共通時刻によるTIME_WINDOW候補を別指定。起点はrequest提示でなく仕様が定めたaccept等のevent。終点が欠落した場合、期限まで完全観測済みならFAIL、途中終了ならUNKNOWN。期限内の観測済み違反は欠落で消さない。
## Reset / gating
reset assertion/deassertionの同期・非同期、極性、優先順位、観測phase、epoch開始条件を仕様で固定。resetを跨ぐ義務はcancel/restart/preserveを明示、未定義はUNKNOWN/SPEC_GAP。cancelはPASSではない。gated clockのedgeと親clockのedgeを別domainとして記録。停止中に存在しないedgeを補完しない。clock停止時の期限はactive edgeまたはwall timeの明示契約に従う。
## Handshake / CDC
valid&&readyを指定edge/phaseで観測してaccept。backpressure中のpayload安定義務は全観測点を比較。X/Zは4値規則に従い、未知のhandshakeをacceptとしない。CDCは送信eventと受信eventの対応ID、同期段数、許容受信edge範囲、reset epochを明示。位相差・metastabilityを固定cycle遅延と仮定しない。デジタル観測だけでMTBFや物理CDC安全性をPASSにしない。
## 診断と証跡
INVALID_WINDOW/CROSS_DOMAIN_CYCLE/PHASE_MISMATCH/RESET_POLICY_UNDEFINED/OBSERVATION_INCOMPLETE/DEADLINE_MISSED/STABILITY_VIOLATION/UNKNOWN_HANDSHAKEを区別。比較器入力に観測区間、欠落区間、domain、epoch、phase、oracle digestを保存。波形上に起点・許容窓・終点・不一致を表示し、仕様/RTL/パタンのanchorへ移動。関連線と右/下dockを維持。
## 受入
固定20ベクタ候補を別登録。TIME_WINDOW等の追加演算子、reset取消状態の正式採否、schema/API/DDL、比較器、実RTL試験は未完了。G0–G7を変更しない。
