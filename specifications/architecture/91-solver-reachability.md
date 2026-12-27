# 91 SAT/SMT・到達性解析 v0.16

## 1. 範囲
P0。35/60/82/90を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: SolverTask, AssumptionSet, TransitionModel, Witness, ProofScope。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
bitvector式のSAT/UNSAT/UNKNOWN/TIMEOUTと遷移系の到達性を分離。初期状態、遷移、環境制約、bound、solver版を固定。4-state未対応はunknown。

## 4. 処理・異常系
条件重複はA∧B、条件穴は合法領域∧¬(A∨B...)、同値は差集合の充足性で確認。到達性は別タスク。証拠と仮定を保存し、RTL由来の到達不能で仕様義務を自動除外しない。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-91-01: 矛盾する仮定、SAT witness、bounded UNSAT、timeoutを区別。
- SYS-91-02: 異snapshot/profileの混用を拒否。
- SYS-91-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-91-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. M3 Solver詳細契約（v0.19、レビュー案）
### 8.1 対象
初期対象は承認済みの二値Bool、有限幅既知bitvector、対応するInt式。非対応演算、4-state、動的外部関数はunknown/unsupportedとし二値化しない。solver製品の選定は実測後。M2は手動根拠・有限列挙のみ。
### 8.2 リクエストと結果
SolverTask {id,kind,snapshotId,profileId,modelDigest,assumptions[],queryExprRef,transitionModelRef?,bound?,timeoutMs,resourceLimit,adapterVersion}。kind=satisfiability/overlap/gap/equivalence/inclusion/reachability/invariant_bounded。assumptionはid,exprRef,origin,sourceAnchorRefs,reviewState。未承認仮定は既定の正式判定に使用しない。
SolverResult {taskId,status,scope,assumptionStatus,witness?,proofArtifactRef?,diagnostics,elapsedMs,inputDigest,solverVersion}。status=sat/unsat/unknown/timeout/error/canceled/unsupported。scope=condition_only/bounded/unbounded（初期M3はunbounded証明を提供しない）。assumptionStatus=consistent/inconsistent/unknown。SAT witnessは変数ID、型、値、時点を保持。証明成果物がない場合はsolverの結果報告であり独立証明検査済みとしない。
### 8.3 クエリ構成
合法領域D、承認済み仮定A、条件Ci、期待Ei。まずSAT(D∧A)を検査。UNSATなら仮定矛盾/空領域を報告し下流の網羅性合格を禁止。overlap=D∧A∧Ci∧Cj。gap=D∧A∧¬(C1∨…∨Cn)。空規則集合のORはfalse。期待競合はoverlapにEiとEjの不一致を追加し、同一観測点・型・時点の場合のみ評価。equivalence=D∧A∧(P XOR Q)。inclusion(P⊆Q)=D∧A∧P∧¬Q。UNSATは指定領域内での結果。仕様上の禁止動作はDから無断除去しない。
### 8.4 有界到達性
TransitionModel {stateRefs,inputRefs,initialPredicate,transitionPredicate,domainRef,assumptionRefs,sourceLayer}。単一domain、明示pre/postを初期対象。k edge以内の到達性は I(s0)∧AND_{i=0..k-1} T(si,ui,s{i+1})∧OR_{i=0..k} Target(si) だけではk未満で終了する経路を取りこぼす可能性があるため、0..kの各長さjについて I∧T^j∧Target(sj) を個別に検査（または同値のincremental方式）。いずれかSATならwitness、全てUNSATならbounded_no_witness、途中unknownなら未判定。初期状態集合が未定義なら開始しない。遷移の未定義を自己ループで補完しない。
### 8.5 反例・キャッシュ・異常
witnessを時系列表へ変換しsolver由来と明示。RTLシミュレーション波形と別レーン。型・制約を再評価してモデル妥当性を検査し、不一致ならerror。cache keyはsnapshot/profile/model/assumption/query/bound/solver版/digest。timeoutを恒久UNSATとしてcacheしない。中断はworkerを停止しpartialを保存。モデル由来の到達不能は仕様要求の除外候補であり人レビュー必須。
### 8.6 受入
SOL-D01 矛盾仮定で網羅性PASS禁止。SOL-D02 [0,7]でx<4とx>=4は重複なし・穴なし。SOL-D03 x<3とx>3で穴x=3。SOL-D04 方向付き包含の差を確認。SOL-D05 k=2で未到達、k=3で到達する状態を区別。SOL-D06 初期状態がtargetならk=0でSAT。SOL-D07 timeout/unsupportedは未判定。SOL-D08 異版cache拒否。SOL-D09 反例を実行証跡に昇格しない。

## v0.32 条件分割・高次探索
[詳細契約](../combination-analysis/condition-partition-exploration-contract.md)。整数区間、骨格、transaction同一性、枝刈り、FIFO例を追加。参照計算10ベクタ照合成功、Node runner全体・意味試験26件は未実行。正式統合未済。

## 探索時のメモリと時間

有限領域は値を逐次生成する。到達性の初期状態列挙にも時間制限を適用する。未決定診断は64件を超える場合に打切りを記録する。探索結果の unknown と timeout の意味は変わらない。
