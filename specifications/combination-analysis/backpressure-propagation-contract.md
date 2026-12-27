# Backpressure伝搬解析契約 v0.53（EXT-116候補）
## 1. 範囲
39/75/43、v0.49信号有効条件、v0.50 lifecycle、v0.52 ownershipを補完。M3静的依存と有限trace、M4 AI候補。既存schema v1不変。構造依存、条件付き因果、実測相関、性能評価を分離。
## 2. 型
FlowControlContract {id,revision,profileId,channelRef,domainRef,offerPredicate,acceptPredicate,capacityRefs,stallRules,resumeRules,sourceAnchorRefs}。PressureEdge {fromObservableRef,toObservableRef,kind,guardRef,eventRelationRef,certainty,sourceRefs}。方向は原因→影響。kind=comb/sequential/capacity/ownership/credit/protocol/cdc。certainty=exact/conservative/unknown。既存Endpoint/ResourceDefinitionを参照。ready=0だけではstallとしない。ready/validではvalid=1かつready=0が提示済み未受理、valid=0はidleまたは別理由の供給不足。credit型は送信資格と実際の受理を分離。
## 3. 静的解析
elaborated driver/loadからREADY/VALID/enable/credit/fullの依存を抽出。MUX条件、slice、instance、FF境界を保存。組合せedgeのみのSCC（自己loop含む）を候補診断。FF/CDCを越えるedgeは組合せloopに含めない。保守的依存や相互排他guardでは実際のloop成立を断定しない。条件の同時充足は91へ、到達性は別。禁止依存は承認済み設計規則で判定。未知blackboxや予算超過はpartial。SCCなしをdeadlock freedomとしない。
## 4. Bufferと伝搬時間
容量C、pre占有q、受理in/out、post=q+in-out。受付条件はIP契約から取得。pre_free_onlyと同edge再利用を区別。登録READYでも残容量/予約/flightを含む安全性が必要。Skid Bufferという名称だけで組合せ遮断や1cycle遅延を仮定しない。下流停止時の吸収可能数は空きと既予約・未到着転送の契約で算出。伝搬遅延は起点/終点のeventRef、domain、phase、条件を明示し、異domainは共通tickまたは明示時間契約で比較。停止前から上流がstallなら新規伝搬時間はunknownまたは非適用。
## 5. 動的解析
PressureEpisode {scopeDigest,channelRef,startEventRef,endEventRef,offeredCount,acceptedCount,blockedCycles,causeCandidates,evidenceRefs,quality}。連続stall区間は観測済みedgeで構成、欠落区間を補間しない。原因候補=downstream_not_ready/buffer_full/credit_empty/owner_busy/protocol_wait/reset/clock_stopped/unknown。複数原因は集合として保持、優先原因は明示根拠がある場合のみ。相関だけで因果を確定しない。反実仮想は独立モデル/solverと同一環境仮定を要求。trace末尾の継続stallはright_censored、固定期限がなければfailにしない。解除後も供給不足と停止継続を区別。
## 6. 既存fixture
AXI REQ-AWA-002/003/005: AW_PENDINGでtarget AWREADY=0ならpayload/owner保持。WRITE中target WREADYをownerに返す、非owner WREADY=0はowner制約。RESP中owner BREADYをtargetへ返す。B stallで新AW拒否、W完了だけで解放しない。VALIDをREADYに依存して立てない環境契約は対象initiatorに適用。NoC REQ-NOC-002..007: pre credit0では同edge returnでも送信不可。ownerのflit待ち、credit枯渇、out_ready=0を別原因にする。pending選択保持、popは受理のみ。固定待ち上限なし。全ネットワークdeadlockは対象外。
## 7. 検証生成と指標
下流stall長0/1/複数、空き0/1/複数、同時入出力、credit return、owner競合、reset、解除、複数原因、欠落観測を33〜35に登録。offered cycle数、accepted beat数、blocked cycle数、観測期間、稼働clock edge数を別集計。stall率=blocked/offered（同一ready/valid scope、offered>0、完全観測）、0分母はnull。throughputは受理beat/観測時間、payload byte換算は有効byte規則必須。重複原因のcycle数を加算して総stallにしない。性能ボトルネックは負荷/構成/測定範囲付き候補。
## 8. UI/API
元階層回路図を固定し原因→影響の経路を強調、組合せ/FF/容量/credit境界を区別。波形、占有推移、stall区間、原因候補、根拠原文を同期。PressureFinding {scopeDigest,contractRef,pathRefs,eventRefs,status,reason,certainty,sourceRefs}。静的と実測結果を別表示。逆索引、SCC、疎な区間履歴、stream cursor、予算とstale管理。正式schema/API/DDL未確定。
## 9. 受入
合成ready/valid分類と小規模組合せSCCのみ簡易確認。実RTL、独立gold、時間伝搬、性能計測、CDC、Skid Buffer実装は未済。
