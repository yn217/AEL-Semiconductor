# 非同期FIFO Clock探索・境界検査 v0.38（候補）
## 1. 範囲
REQ-AF-001〜007、VP-AF-01〜08、v0.37を補完。default 32×8。デジタルedgeモデルであり物理CDC証明ではない。
## 2. ClockPlan
候補入力 {wPeriod,rPeriod,rPhase,endTick,stops}。整数ns、period正、0<=rPhase<rPeriod、endTick非負。停止区間はdomain別半開区間[from,to)、重複禁止。wclk初回0、rclk初回rPhase。停止中の予定edgeを削除し、再開後は元位相に復帰する評価モデル。edge番号は実際のedgeのみ連番。同tickは一group。resetとedge衝突は現契約で拒否。初期resetはclock開始前に別配置。参照関数は小整数正常入力、read停止1区間のみ。製品ではBigInt、入力検証、両domain停止、最大edge予算、cursorが必要。
## 3. 探索軸
周期組 (2,2),(2,4),(4,2),(2,3),(3,2),(3,5),(5,3) ns。各rPhase=0..rPeriod-1、合計21 plan。gcdで同時edge可能性を分類し、lcm周期内の相対位相を列挙。有限horizon内の実在は別確認。停止軸 none/write/read、停止開始occupancy 0,1,2..6,7,8、再開時要求有無。reset軸 none/empty/middle/full、解除順 write-first/read-first/same-observed。pointer軸 0,7,8,15,other。request軸 idle/write/read/both。直積は候補、合法性・到達性を別判定。未到達目標はunknownまたは未探索、除外には承認根拠。
## 4. Checker分離
A local acceptance=ready && request && !flag、reset中0。B 独立queue、共通pre、順序、0..8。C binary mod16、未受理保持、送信Gray一致と連続更新1bit。D 同期済み相手Grayをdecodeしwrite差=(wbin-rsync+16)%16、read差=(wsync-rbin+16)%16。差8/0はfull/empty論理境界。登録flagのphaseと遅延は実装契約確定まで厳密一致を要求しない。同期観測欠落unknown。保守的解除遅延は許容、overflow/underflowは禁止。E 各bit2段、stage1機能fanout禁止、domain/reset構造。F 物理skew/RDCはEDA証跡。受信Gray連続値の1bit制約は禁止。
## 5. 停止回復
read停止→満杯→write拒否→read再開→受理read→同期反映→write再開を別checkpoint化。逆方向も検査。停止中固定期限なし。再開後進行性はclock継続、要求継続、同期反映などの仮定付き。厳密解除cycleはTBD。reset後rd_data値は原文未定義、validと旧データ有効応答禁止を検査。
## 6. 探索状態
planKeyは周期・位相・停止・horizon・profile・原文digest・ruleVersion。生成/実行/判定/承認を分離。予算超過deferred、未観測unknown。plan数を義務充足率に流用しない。
## 7. 検査
固定schedule3件と送信Gray全16遷移を参照照合。21 plan全実行、実RTL、同期checker、型schema、Node runner自体、独立レビューは未済。
