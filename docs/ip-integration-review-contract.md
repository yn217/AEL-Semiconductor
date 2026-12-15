# IP統合・接続自動レビュー契約 v0.62（EXT-125候補）
## 1. 範囲
39/50/54を補完。M3候補。既存MVP/schema v1不変。仕様意図、elaboration事実、検証義務、実行証跡を分離。接続修正は提案のみ。
## 2. 入力と識別
IntegrationScope {snapshotId,profileId,topRef,elaborationDigest,ipReleaseRefs,modeRefs,contractDigest,adapterVersion}。EndpointKey={instancePath,portSymbolRef,unpackedIndices,packedSlice}。instancePathはgenerate indexを含む構造化列。同名別instanceを混同しない。ConnectionObservation {sourceRefs,targetRefs,netRef,bitMappingRefs,conversionRefs,driverRefs,sourceSpans,quality}。明示接続、named/positional、implicit、wildcard、interface/modport、generateをfrontendで解決。未取得IP/blackboxは境界情報のみ、内部完全性unknown。
## 3. 接続照合
承認済みBindingと実接続を独立取得し、期待→実装、実装→期待の双方向照合。missing/extra/miswired/ambiguousを区別。型はelaborated packed/unpacked shape、signedness、4-state、direction、modportを比較。SVの合法な暗黙拡張・切捨ても仕様許可がなければ候補診断。v0.51のbit offsetと変換契約を再利用。対象bitの欠落・重複を検査、明示replication/fanoutと誤接続を区別。複数driverはnet種別、resolution、guard、同時駆動可能性を検査し一律違反としない。inout/tri-state未対応はunknown。入力open、出力未使用、tie-offを別分類。tie-offは幅、4-state値、mode、reserved bit、active polarityと承認根拠を要求。未接続を0と推定しない。
## 4. Protocol
各方向のproducer guarantee Gとconsumer assumption Aについて共通環境E、適用条件Cの下で E∧C∧G∧¬A の反例探索。前提矛盾・Gの実現可能性・到達性を別確認。片側欠落はunknown。逆方向READY/responseも独立照合。VALID保持、payload安定、受付、ID scope、ordering、outstanding、burst、byte enable、error、reset、timeoutを確認。幅変換/CDC/bridgeは変換前後のtransaction対応、分割結合、部分beat、応答集約、順序、資源容量を明示。規格名一致のみで互換判定しない。有限UNSATは範囲限定。
## 5. AddressとIRQ
50の半開区間をBigIntで比較。byte正規化、address幅、overflow、decode mode、alias/remap、優先順位、権限、burst跨ぎを検査。重複は同時有効guardと変換先を確認、意図的aliasは承認必須。穴は予約/非法応答/未定義を区別。IRQはsource→controller→CPUの経路、edge/level、polarity、mask、pending、clear、ID、共有線の集約規則を確認。IRQ番号一致だけで合格にしない。
## 6. Domainと性能
40/v0.60に従いclock/reset/power関係をmode別に検査。CDC/RDC、level shifter、isolation、retention、clock停止時の進行、reset解除順序を義務化。周波数一致は同期の根拠でない。v0.59のpayload帯域、latency、outstanding、credit、共有資源を同一scenarioで比較。producer要求帯域がconsumer保証を超える場合は契約矛盾候補、peak値のみでは持続帯域保証不可。backpressure伝搬、comb loop、deadlockはv0.53/54の別判定を参照。
## 7. 統合検証義務
IntegrationObligation {id,scopeDigest,connectionRefs,requirementRefs,scenarioRef,conditionRef,expectedRef,checkpointRefs,sourceRefs}。接続両端の仕様から受付/保持/完了/異常/境界/同時動作を生成。複数master競合、address境界、stall×reset、IRQ×mask、power transition×inflight、credit枯渇、ID再利用を33〜35へ登録。IP単体PASSを統合PASSに昇格しない。期待未定義はgap候補、未探索は未探索。義務IDは構造化scopeと意味digestで安定化。
## 8. 判定と増分
IntegrationFinding {ruleRef,scopeDigest,expectedRefs,observedRefs,affectedRefs,status,reason,sourceRefs,witnessRef,limitations}。status=match_scoped/conflict_candidate/missing_candidate/extra_candidate/unknown/not_applicable/not_run/stale。明示非適用根拠必須。入力欠落、解析打切り、曖昧対応はunknown。根本原因と派生診断を関連付け、集約で個別義務を消さない。旧新依存閉包で再評価、完全digest一致時のみcache再利用。
## 9. Workbench
階層回路図の元配置を固定し、選択net/slice/両端portを強調。接続表、両端仕様、RTL、adapter、address map、domain matrix、検証義務へ同期。図の表示線と実netの対応をstable IDで検査、見た目の交差を電気接続と解釈しない。大規模設計は階層単位の索引とページング。正式schema/API/DDL未確定。
## 10. 合成fixture
32→64接続で変換契約欠落は幅不一致候補、明示変換ありでもprotocol検査は別。隣接address区間は非重複。ready/validではvalidのみで受付しない。以下は合成scalar試験であり実RTL/solver/EDA未実施。
