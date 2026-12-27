# HW/FW仕様整合性契約 v0.56（EXT-119候補）
## 1. 範囲
37/45/50、時間契約、構成差分契約を補完。M3静的比較と操作trace、M4 AI候補。既存schema v1不変。仕様正本、RTL観測、FW実装、RAL、実行証跡を独立管理。
## 2. 型
FirmwareProfile {id,revision,hwProfileRef,sourceDigest,compileProfileRef,targetAbi,endian,mmioAdapterRef,sourceAnchorRefs}。RegisterMapping {fieldRef,instanceRef,fwSymbolRefs,rtlSymbolRefs,ralRefs,addressSpaceRef,translationRef,scopeDigest,reviewRef}。FWAccess {id,kind,addressExpr,widthBits,valueExpr,byteEnableExpr,guardRef,orderingRef,sourceRefs}。kind=read/write/rmw/barrier/poll。ソース上の操作と実バス受理イベントを区別し、最適化・割込み・並行thread・posted writeを考慮する。
## 3. 静的比較
C/C++ macro/enum/struct/inline accessorを対象compile条件で解決。ABIのpadding、bitfield配置、型幅、signedness、整数promotion、shift範囲、volatileを保持。未解決macroやpointerはunknown。実行不能な任意スクリプトは実行しない。base+offset+index*strideを任意精度でbyte正規化、address translation、alias、権限、alignment、endianness、access幅、lane mappingを照合。maskとshiftをfield範囲と比較。FW header一致はRTL動作保証ではない。仕様未定義bitをreservedと推定しない。
## 4. CSR意味比較
37のAccessPolicy/RegisterEffectを参照。RO/RW/WO/W1C/W1S/RC、lock、shadow、self-clear、write-onceを受理時点と副作用で評価。応答errorと副作用は独立。W1Cに対するread-modify-writeは読み出した他の1bitを意図せずclearする候補。対象bitのみwriteする方式も混在RW fieldやreserved規則に依存するため万能修正としない。byte enableはbus laneからfield bitへ明示変換。同edge SW/HW/reset競合は共通preから承認済み優先規則で評価、未定義はgap候補。
## 5. 操作順序
FirmwareSequence {id,profileRef,steps,edges,initialConditionRefs,completionRefs,assumptionRefs,sourceRefs}。stepはaccess/wait/irq/reset/barrier、edgeはprogram_order/required_before/observed_before。CPU発行、interconnect受理、device更新、応答、FW観測を区別。初期化のclock enable/reset release/config/startはIP固有契約で順序を定義。volatileだけでdevice到達順を保証しない。barrierの効果はCPU architecture、memory attributes、shareability、bus/bridge契約に依存。readbackによるposted write完了も明示保証が必要。並行ISR/thread/DMAの競合をpartial orderで探索、同一threadのソース順だけで全順序化しない。
## 6. Polling/Interrupt
poll開始、観測条件、timeoutの時間基準、最大回数、clock停止、error pathを定義。FW timeoutとHW latency違反は別。期限なし待ちを直ちにdeadlockとしない。raw event/pending/mask/IRQ/ack/clearを45に従い区別。mask中pending保持、unmask、clearと再発生、level再通知、ISR中の別source発生を探索。IRQ通知とmemory可視性の順序は明示契約が必要。
## 7. DMA共有memory
descriptor/dataのownership、CPU cache clean/invalidate、coherency、doorbell、completion、buffer再利用を契約化。cache maintenanceとbarrierを同一視しない。coherent/noncoherent、IOMMU mapping、address width、alignmentをprofile別に保持。具体的命令列は対象architecture未確定ならunknown。FWが完了前にbuffer再利用する候補をlifecycle/ownershipと照合。
## 8. 合成fixture
37のSTATUS offset 0x10 bit0 IRQ_PENDING W1Cを使用。既存例のHW setとSW clear同時優先はTBDのまま。別の仮set優先fixtureでは next=(old & ~clear)|set、clear優先なら next=(old|set)&~clear。clearは受理writeかつbit0 lane有効かつwriteData bit0=1。優先未定義で両効果が競合すればunknown。2bit W1CのRMW例は新規合成例: old=3、bit0 clear意図、writeData=3なら両bit clear。既存STATUSのreserved bitをW1Cへ変更しない。
## 9. 検証・結果
HWFWFinding {scopeDigest,kind,contractRefs,fwSpans,rtlSpans,eventRefs,status,reason,expected,observed,witnessRef,limitations}。status=match_scoped/diff_candidate/gap_candidate/unknown/not_run/stale。33〜35へaddress/field/old value/byte enable/SW×HW×reset/ISR interleave/ordering/timeoutを登録。09の義務へ接続。静的候補、独立oracle、実FW実行を分離。変更時は10の依存閉包でstale。UIはregister bit帯、FW/RTL/RAL/原文、操作timeline、IRQ波形、差分を同期。正式schema/API/DDL未確定。
## 10. 受入
合成1bit W1Cと2bit RMWのみ簡易評価。実C frontend、ABI、RTL、CPU memory model、DMA coherency、独立gold未実施。
