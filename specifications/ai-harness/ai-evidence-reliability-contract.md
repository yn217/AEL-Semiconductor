# AI判断の信頼性・根拠評価契約 v0.77（EXT-144候補）

## 1. 目的・適用範囲
14/26/66/79〜88、v0.45/63/65/66/73/76を補完する。仕様解釈、RTL差分、検証義務、仕様漏れ、検証結果について、AIの主張を原文・適用条件・導出・反証・実行証跡に分解し、設計者が採否を判断できるようにする。「AIが自信90%」「3モデル一致」「参照リンクが多数」という情報は正しさの証明としない。M3は版固定・型・根拠・限定意味検査、M4はAI候補・独立反証。M0〜M2、既存schema v1、正式API/DDLを変更しない。AI主張の信頼性、設計正本の承認、検証実行とsign-offは独立した評価軸である。

## 2. 主張単位・証拠グラフ（候補型）
Claim {id,attemptRef,targetKey,scopeDigest,claimKind,conditionRef,quantifier,propositionRef,observableRefs,phase,window,sourceLayer,expectedOrigin,dependencyRefs,contextManifestRef,originalTextRef,limitations}。
claimKind=normative_expectation / rtl_behavior / execution_result / verification_gap / specification_gap / equivalence / reachability / recommendation。量化=universal/existential/instance_observation/unspecified; 1文に複数の条件・期待・作用・時点を含む場合は原文を保持し、独立判定可能な子claimへ分割。例えばFIFO Full同時要求ではwrite拒否、read受理、占有数減算、pointer/メモリ保持、read応答の各主張を別管理する。親claimが正しい一部分だけで全文を支持済みにしない。

EvidenceItem {id,kind,sourceLayer,artifactId,anchorRefs,rawDigest,scopeDigest,originRef,producerRef,dependencyRefs,inspectionRef,validity,limitations}。
kind=approved_spec_span / approved_decision / elaborated_rtl / typed_derivation / solver_result / validated_proof / validated_witness / observed_trace / run_manifest / checker_assessment / stimulus_conformance / coverage_analysis / retrieval_audit / independent_review / ai_interpretation / user_review。
EvidenceLink {claimRef,evidenceRef,relation,requiredness,coverageRef,verificationRef,provenancePath}。
relation=supports / refutes / qualifies / contextualizes / insufficient / unrelated; 必要条件と補足資料を分離。原文spanの存在確認と意味的な支持は別。派生根拠は最終的な一次根拠と導出を辿れること。AI要約・他AI結論・派生グラフの循環から新しい独立証拠を作らない。未承認のAI型式化は承認済み原文とは区別し、人の解釈承認と機械チェックを記録。

## 3. 主張種別と必要な根拠
| 対象 | 最低限の必要根拠 | 代用不可 |
|---|---|---|
| 仕様の期待 | 承認済み仕様/設計判断、適用条件・例外・時点、直接引用又は再検査可能な導出 | 実RTL、既存SVA、AI多数決 |
| RTL動作 | 対象instance、elaboration・define・parameter・clock/reset・型を固定した構文/意味解析または実トレース。主張範囲に対応する検査 | 同名別instance、テスト名、仕様の期待のみ |
| 実行結果 | 実行manifest、実stimulus、checker適用/観測・終端、ログ/trace、対象runと版 | AIの要約、合成期待値、RTLコンパイル成功 |
| 検証不足 | 原文義務、条件/観測/期待・checkerの有効性、既存検証の充足集合・未処理を照合した反例 | 「似たテストがない」、Coverage%単独 |
| 仕様未定義/曖昧 | 検索scope・インベントリ、参照閉包、共通規則/例外、導出可能性と対立解釈 | grep 0件またはAIが知らないこと |
| 同値・到達性 | 承認済みモデル、仮定・初期・型・時点、証明又は検証済みwitness、範囲・抽象化の根拠 | 有限試験PASS、未到達観測、solver文字列だけ |
| 設計提案 | 動機、対象制約、仮定、候補による影響、検証義務 | 既存正本の事実としての記載 |

同じEvidenceItemを複数claimへ付けることは可。ただし各claimの必要条件に対する意味的な対応を個別検査。sourceLayerを一方向にすり替えない。仕様モデル、RTLモデル、実行観測、合成例を同じsourceTypeに集約しない。

## 4. 信頼性ベクトル・判定順
EvidenceAssessment {claimRef,scopeDigest,policyDigest,contextStatus,identityStatus,authorityStatus,typePhaseStatus,derivationStatus,semanticStatus,independenceStatus,executionStatus,reviewStatus,blockingReasons,evidenceLinks,limitations}。
- 根拠の同一性（存在・span・digest・scope・実際に提示された資料）。
- 根拠の権威（仕様正本、候補、実装、実行証跡。承認有効性）。
- 適用条件・型・符号・bit幅・時点・有効条件・domain・transaction identity。
- 導出の再現性と結論の強さ（局所SAT、有限照合、有限証明、非有界証明、実観測等）。
- 独立性（一次根拠共有・導出依存・agent lane可視性、独立検査の実施）。
- 実行/観測/反証の有無、人による裁定。

MUST: invalid/forbidden/staleを先に遮断し、必須資料の未取得、表現不適合、unknown、矛盾、反証の未解決、必要な検査未実行を独立診断として保存する。数値の重み平均により必須不足を相殺しない。staleや不許可の証拠は現行の支持/反証計算から除外し履歴として表示。複数有効根拠のうち1件が反証する場合、件数多数決で捨てない。候補の主判定は優先度を持つが、すべてのblockingReasonsを保持する。

## 5. 意味的支持・反証
承認済み前提E、claim適用条件C、評価対象の一次根拠を型付き関係S、主張Pとする。scope/observable/time/許容関係と量化を固定する。E∧C∧Sの充足可能性と、一貫した初期状態/必要な観測を先に検査。空集合や矛盾仮定はempty_or_inconsistent/unknown、支持ではない。
universalの場合、E∧C∧S∧¬PのSATはモデル内反例であり普遍主張を支持しない。E∧C∧S∧PもSATならmixed_relation（条件が粗い、許容値が複数、又は観測が不足する可能性）。反例の法的入力・到達性・抽象化・モデル対応を別確認し、未確認はcounterexample_candidate。¬PがUNSATかつ必要な非空性、モデル/仮定/証明妥当性が確認済みなら、そのモデルscope内でentailed_scoped。existentialはSATの検証済みwitnessでscoped_exists、規定scopeの全体UNSATと検証済み証明でscoped_absent。有限BMCのno witnessは有限範囲だけで、実RTLの非到達や適用除外を意味しない。未対応X/Z、CDC、時間/型、timeout、未知観測はunknown。RTLに対する推論にはv0.45の対応、checkerにはv0.66の独立expected/actual、到達性にはv0.65を適用。
仕様が許容する複数選択肢に対して、ある実装が1選択のみ実施することを直ちに要求不足としない。必要な進行・応答義務は別途評価。曖昧自然言語を無断で任意値許容に変換しない。有限traceの1件が要求どおりだったことは普遍主張の証明ではない。

## 6. 不在主張・相反する証拠
仕様gapは既知scopeの未定義候補。完全な登録済み参照閉包・検索範囲、既知の共通規則から期待を導出できない評価、設計者が確認すべき質問を保持。検索未完了・参照未取得ならincomplete_search。既知仕様の範囲で検索しつくしても「世界に仕様が存在しない」を主張しない。検証gapは適用条件と既存承認済みcheckpoint充足領域の差分（v0.63）。未承認対応・未実行checker・到達未確認を区別し、検証不足候補を保持する。
相反する根拠が見つかったとき、観測条件/構成/時点が異なるだけか、実質的矛盾か、仕様とRTLの差かを分類。対立する原文を削除・編集せず、影響を示し人の裁定を要求。根拠のrevocation/変更は子claim、導出、証明、レビューへ逆伝播する。相互循環する派生claimは外部根拠・独立検査で裏付けるまでunsupported。相関のあるモデル、同一検索/要約/一次根拠は独立票数とみなさず、v0.73のlane監査を併用。

## 7. 判定・承認境界
claimの主状態候補=invalid_reference/forbidden/stale/needs_input/incomplete_search/unsupported/unknown/conflict/counterexample_candidate/refuted_scoped/supported_scoped/gap_candidate/recommendation_candidate。supportLevelはdirect_source/scoped_derivation/validated_model_witness/finite_enumeration/bounded_proof/unbounded_model_proof/observed_run等を別途複数保持し、順序付き単一ランキングにはしない。直接引用であっても適用解釈が未確認ならunknown。refuted_scopedはそのclaimの限定反証であり、設計不具合の正式確定ではない。
ReviewDecision {claimRef,assessmentDigest,scopeDigest,reviewerRef,decision,reason,requiredCheckRefs,unresolvedRefs}。採用は対象kindの必須ゲート、承認者権限、原文/評価digest、反証解決、既存review規則を満たすときのみ。AI候補がsupported_scopedでもレビュー済みにはしない。検証実行のPASSは実run契約のみから取得、信頼性ラベルから合成しない。formalの証明とsimの実観測を別表示し、waiverは承認根拠と有効期限を別管理。複合claimは全必須子の判定が揃うまで完全支持としない。信頼性ベクトル変更時は採否の再レビュー候補にする。

## 8. モデル自己信頼度・経験的評価
modelReportedConfidenceは生出力の参考値、形式・範囲・意味・由来を記録してもgateに使用しない。モデル全般や個別出力の正答確率を推定する場合は別の実験契約を必要とする。Goldを開発/評価に分離し、独立評価者が原文・許容代替・曖昧/未定義・正常対照・不正根拠を定義。データ漏洩、同系列候補の重複、評価後の正解改変を管理。
対象インベントリNの各targetはcorrect/incorrect/abstained/unprocessedを排他的に集計（誤候補複数の詳細は別台帳）。selective accuracy=correct/(correct+incorrect)、decision coverage=(correct+incorrect)/N、全対象当り正解率=correct/N、誤確定率=incorrect/N。未処理/棄権を削除しない。claimレベルprecision/recall・必須根拠recall・unsupported/矛盾誤採用・正常誤報・反証発見率は26/88の分母で別計測。分母不明・0はnull/N/A。棄権正当性は別評価。
校正は明確に定義したprobabilityとラベルの対がある場合に限り、独立評価のscore binごとのn・平均予測・実測正答率・不確実性を示す。設定変更、IP/claim種別・構成・時点・難度の分布変化で再評価。少数・母集団不一致では未校正と表示。単一平均、モデル間一致率、AIの自己評価に基づく閾値自動承認は禁止。判定・棄権・未処理・費用・人修正時間を同じscopeでbaseline比較。実測前の精度改善率を主張しない。

## 9. FIFO/AXIの例（仮想claim）
- 同期FIFO depth8、Fullでrd_en=wr_en=1。「writeも受付する」はREQ-FIFO-003/007のpre-full受付規則に反する。AI一致でも支持しない。read受付とpost occupancy=7の正しい期待が別claimで支持されても、write pointer保持/メモリ非更新の確認がなければ同時操作の検証全体を合格にしない。
- AXI Write ArbiterのWLASTは提示だけでownerを解放しない。WVALID∧WREADY∧WLASTを受理条件として、stall中のowner保持・B応答前の新規AW制約を時点別に扱う。「1回stallを観測し保持した」という実観測と「全stallで保持」の普遍主張を分離。実トレースがない場合は設計例であり実RTL検証済みではない。

## 10. Workbench・処理
原文・AI主張・RTL/パタン/証跡の左右（又は上下）比較、claim選択で根拠spanと条件・時点へジャンプ。根拠カードは種類/版/出所/支持・反証/検査状態/量化範囲/未確認を区別。親claimの子リスト、相反する根拠、旧版stale、未取得資料への再取得操作、保留/却下理由を表示。数値信頼度を緑のPASSにするUIは禁止。対象数、主判定、必須根拠不足、未判定、未処理、人承認、実行PASSを別集計。
Coreはclaim→evidence reverse indexとscopeDigestでキャッシュ無効化。意味検査の対象を分割し、予算停止をpartial、既存WorkItem/attemptで再開。外部送信は87/97/76の許可範囲、秘密を含むprovenance/exportは最小化。正式schema/API/DDLは別レビュー。

## 11. 受入
REL-X01〜X08: 根拠のない高自己信頼度、AI全員一致、原文span偽造、同名別instance、古い版、原文条件欠落、仕様期待へのRTL根拠代用、未承認原文を検出。
REL-X09〜X16: 空領域、有限検査による過大主張、混合許容、反例未検証、X/Z未対応、実行未終端、checker未適用、検索未完了を検出。
REL-X17〜X24: 根拠循環、親claim一部未支持、反証未解決、承認境界、再取得・stale、正解分母/棄権/未処理、分母0、集団変更による再評価。
合成参照試験は有限の事前正規化済み許容行・ゲートフラグ・分類済み評価台帳のみに限定。参照runnerのspecは適用承認済み原文/設計判断を正規化した根拠型、approvedは当該kindの必要な出所検査済みフラグである。reviewの簡易ゲートはsupported_scopedの主張のみ対象で、gapや提案の裁定を実装しない。実自然言語含意、型・RTL解析、正式solver/proof、真の依存閉包、独立AI、gold、統計校正、GUI/DB・実RTL試験は未実施。候補仕様・試験は正式採用や品質保証を意味しない。
