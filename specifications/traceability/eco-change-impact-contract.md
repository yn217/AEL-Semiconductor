# ECO変更・影響管理契約 v0.61（EXT-124候補）
## 1. 範囲
10、v0.30、v0.47、v0.60を補完。RTL/Netlist/physical/constraint ECOを管理。M3論理影響、M5 EDA連携候補。MVP/schema v1不変。ECO実行や等価性証明は既存EDAを利用。
## 2. 変更単位
EcoSession {id,baseSnapshotId,baseCommit,baseArtifactDigests,profileRefs,stage,changeIntent,allowedScope,expectedBehaviorChanges,owner,reviewRefs}。stage=rtl/synthesis/post_cts/post_route。intent=preserve_behavior/fix_behavior/physical_only/mixed。意図は証明ではない。EcoDelta {beforeRef,afterRef,kind,instanceRef,bitRanges,sourceRefs,mappingQuality}。追加/削除/置換/再接続/定数/幅/parameter/clock/reset/constraint/placement/routeを区別。rename/flatten/複製は多対多mapping、曖昧な対応はunknown。生成物と生成入力を両方固定。
## 3. 影響探索
旧新の依存graphの和集合で変更起点から影響方向に閉包。削除辺も保持。data/control/clock/reset/power/address/ownership/constraint/verification依存を分類。bit sliceとguardを保存、guard不明は保守的に含める。FF境界で探索を無条件停止しない。feedback SCC、blackbox、未解決階層、budget打切りを記録。論理cone外でも共有clock、電源、配線、負荷、隣接coupling、IR/EM影響は別探索。ImpactEntry {targetRef,scopeDigest,reasonPaths,certainty,requiredAction}。完全なgraphと対象義務の依存証明なしにunaffectedを確定しない。
## 4. 機能等価性
EquivalenceScope {beforeDigest,afterDigest,profileRef,observableRefs,stateMappingRef,initialRelationRef,assumptionRefs,modeRefs,blackboxRefs,proofMethod,bound}。組合せ等価と逐次等価を区別。retiming/state encoding変更は状態対応と観測時間関係を要求。reset/scan/test/low-power modeの除外は明示承認。結果=proven_scoped/counterexample/bounded_no_difference/unknown/not_run/stale。bounded結果を無限時間証明にしない。意図した機能修正は旧版との差を期待し、新仕様に対する検査と変更許可範囲外の等価性検査を分離。許可差分はobservable/guard/phase/value relationで指定し、module全体の差を許可しない。blackbox一致仮定は明示。
## 5. 物理ECO
cell sizing/Vt swap/buffer挿入/metal reconnect/spare cell/clock変更を分類。論理等価でもSTA setup/hold/recovery/removal/gating、CDC/RDC、DRC/LVS、電力、IR/EM、SI、antenna等の再評価義務を工程・変更種別・承認policyから生成。変更局所だけのSTA結果で全corner合格としない。SPEF/netlist/SDC/UPF/libraryとstageをv0.60に従い固定。SDF GLSはannotation coverage、min/typ/max、timing check設定、対象netlist版を記録。旧SDFを新版へ無断転用しない。
## 6. Regression選択
義務集合を先に確定し、pattern/checker/formal/EDA jobとの対応から候補を選ぶ。必須smoke、変更直接義務、間接義務、境界・負例、既存不具合再発、統合義務を含む。set coverによる削減は同一scopeで義務充足が確認された候補のみ、checkpointの意味・刺激到達性を保持。選択不能義務はblocked。依存不完全時は保守的拡張または全regression候補、未実行をPASSにしない。時間予算は優先順にのみ作用し必須義務を削除しない。
## 7. 証跡再利用
EvidenceReuseDecision {oldEvidenceRef,newScopeDigest,obligationRef,dependencyProofRefs,decision,reason,reviewRef}。decision=reuse_candidate/rerun/unknown。変更なしの意味射影、profile、assumption、checker、stimulus、tool policy、依存閉包が一致し、必要な証明がある場合のみ再利用候補。旧証跡自体はimmutable、現行への対応は別承認。旧版pin製品は無断失効しない。coverage分母変更時は再計算。waiverは自動継承しない。
## 8. GateとRollback
draft→impact_review→checking→needs_review→eligible→applied。blocked/incomplete/stale/canceled別。v0.47の独立GatePlan、実diff、必須check、candidate digest、CASを再利用。AIが検査や期待値を同時変更して合格を作ることを防ぐ。rollbackは旧成果物を参照する新変更session、現在baseとの競合、後続ECO依存、必要再検査を確認。履歴削除やforce pushを標準手順にしない。RTL/netlist/制約/寄生/証跡の組を整合したmanifestで管理。
## 9. UI
before/after固定階層図で追加/削除/変更netをoverlay、信号sliceと影響経路、変更理由、等価性反例、再検証義務、未判定を表示。物理座標viewは別。対象義務数、選択済み、未対応、実行済み、PASS、FAIL、staleを分離。正式schema/API/DDL未確定。
## 10. 合成例
FIFOのfull時write受付変更は機能修正候補。受付、occupancy、pointer、memory、出力順序、同時read/write、上位backpressureを再評価。単なるbuffer挿入は論理等価性と物理再評価を別に要求。以下の試験は合成graphと判定のみ、実RTL/LEC/STA未実施。
