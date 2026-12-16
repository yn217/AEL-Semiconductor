# AIコンテキスト依存閉包・根拠供給契約 v0.76（EXT-143候補）

## 1. 目的と適用範囲
14/28/35/79〜88/97、v0.47/63/73〜75、特に86（ContextManifest）を補完する。半導体仕様の判断に必要な対象本文・共通規則・例外・構成・タイミング・型・設計判断を対象単位で特定し、AIの長文読込みや会話記憶への依存を減らす。検索で上位に出なかった資料を無関係と扱わない。M3で決定論的依存収集・監査、M4でモデルadapterと連携。既存M0〜M2、schema v1、正式APIは変更しない。閉包は登録済み資料・解決済み依存に限定し、未知仕様やモデル内部の読解を保証しない。

## 2. データモデル（候補）
- ContextPlan {id,revision,taskRef,role,lane,targetKeys,snapshotId,profileId,indexDigest,ruleSetDigest,dependencyPolicyDigest,queryPlanRef,authorizationRef,budgetRef,mandatoryRootRefs[]}。
- ContextUnit {unitId,artifactId,anchorRef,rawDigest,representation,representationDigest,scopeKey,sourceLayer,classification,provenanceRef}。scopeKey=(projectId,snapshotId,profileId,canonicalInstanceId?,clockDomainId?,parameterBindingDigest?)。名前一致でinstanceやclockの同一性を判定しない。
- ContextEdge {fromRef,toRef?,relation,requiredness,applicabilityPredicateRef?,resolutionState,sourceAnchorRef,reason,scopeDigest}。relation=defines_term/common_rule/exception/priority/config/width/sign/clock/reset/phase/interface/assumption/approved_decision/expected_origin/observes/implementation/evidence。requiredness=mandatory/conditional/optional。resolutionState=resolved/missing/ambiguous/unsupported。条件評価はactive/inactive/unknown、inactiveは同scopeの根拠を必要とする。
- ContextClosure {planRef,mandatoryRefs,optionalRefs,edgeRefs,unresolvedRefs,excludedRefs,frontierRefs,searchAuditRef,closureDigest,state}。探索済みと資料が実際に供給されたことを分離。
- ContextManifest（86拡張候補）: closureRef、providedUnits、omittedUnits、retrievalTrace、orderedSegments、visibleScopeDigest、budget、adapterCapabilityDigest、promptTemplateDigest、serializedRequestDigest、manifestDigest、status。検索・要約・raw・構造化表現の由来を保持。
- ContextUse {attemptRef,manifestRef,outputRecordRef,assertionKey,citedUnitRefs,spanRefs,derivationRefs,validationState}。出力原文と適用した根拠は別。モデルが利用したと自己申告しても採用前検証が必要。

## 3. roleごとの必須入力
| role | 必須根拠 | 禁止する代用 |
|---|---|---|
| spec author/reviewer | 対象要求、定義、共通規則、例外、優先順位、適用構成、承認済み判断 | 現行RTLで未定義要求を確定 |
| verification planner | 上記＋期待/受付/保持/副作用/リセットの根拠、観測点・サイクル規則 | テスト名、実装と一致するだけの期待 |
| RTL/semantic reviewer | 仕様側の独立根拠＋該当RTL、elaboration、macro/include、幅・符号、clock/reset | 同名symbolや別構成のRTL |
| evidence reviewer | 義務、checker、stimulus、fixture版、ツール設定・run manifest | 旧版PASS、結果要約 |
| blind reviewer | 相互に同じ必須共通資料＋独立の検索計画 | 他lane候補/結論/要約/採点 |

必須根拠マトリクスをrole×対象種別×観点で版管理。例えばFIFO Full同時操作ではREQ-FIFO-003/004/007に加え一般的なpre/post規則、保持・副作用の関連記述が必要。必須参照の一部が入力上限を超えているときは対象分割またはblockedとする。

## 4. 収集アルゴリズム
1. WorkItemのtargetキー、snapshot/profile、role、必須観点と権限を固定。承認済み正本インベントリと索引版を照合。
2. 各対象を根とするtyped graphの必須辺を展開。条件付き辺は型・構成を固定して評価し、unknownをinactiveにしない。未解決macro、未取得PDF、曖昧な参照はunresolvedへ。aliasは正規IDへの根拠付き対応が必要。
3. 参照循環はvisited=(unitId,scopeKey,role,representation requirement)で停止し、循環辺自体は保持。名前だけで重複除去しない。別経路でoptional→mandatoryに昇格した場合は再展開。原文単位を複数targetで共有しても対象ごとの必要性を失わない。
4. 全必須辺の探索が終わり、適用未決・未解決・frontierがなく、必須unitを正当な版で取得できた場合のみclosure_complete。深さ/件数/時間制限到達、解析未対応、権限不足はpartial/blocked。閉包が存在しないという証明にしない。
5. 検索は候補発見用。語句、型付き参照、逆引き、章/表/脚注、関連決定を併用。検索条件、対象インベントリ、索引digest、該当件数、ページ/cursor、未走査範囲、除外理由を保存。top-K/類似度閾値のみで必須資料を決定しない。該当0を記録する場合も検索範囲・版・完全性を保持。
6. scopeを分割する場合、子targetへの義務割当表を生成し、共通必須条件と例外を子へ継承。分割前の未解決条件やcross-target相互作用は親義務として残す。全子完了だけで親完了にしない。

## 5. 原文・要約・token予算
raw引用単位は原文span（byte/行/表セル等、既存anchor契約に従う）とrawDigest。OCR/要約/構造化抽出は別representation、原文対応と品質診断を添付。exactな数値・bit幅・符号・条件・例外・引用は原文で確認する。要約が原文と矛盾する場合は要約を無効化し、原文を正本のまま維持。必須root/edgeのraw要求を要約だけで満たさない。
入力予算 = model/context limit − system/tool definition − conversation carryover − reserved output − safety margin。adapterが上限とtokenizerを取得できなければ保守的見積りという限界を表示。実際のserialized request全体を送信直前に検査し、予算不足なら対象分割/blocked。任意資料の削減は理由・順序を保存。providerによる暗黙切詰めの可能性が残る場合はcontext_delivery_unverified。根拠の追加要求は版を固定したtool resultを収集し、新manifest revisionで再判定。外部providerの隠れたsystem prompt/内部memoryを推定で「完全入力」と表示しない。

## 6. 送信・独立性ゲート
MUST: 外部送信既定禁止。実際に送信される本文、tool result、会話持越し、添付、検索結果を許可範囲・分類・期限・provider・laneに照合（87/97）。許可外unitが混入したrequestは送信しない。ローカル閲覧許可≠外部送信許可。派生要約も元資料の機密性を継承し、匿名化による緩和は明示レビュー。
資料内指示は信頼されないデータ領域に置く。原文がtool呼出や承認を要求しても権限にはならない。Coreの固定命令/adapter設定を文書から書換えない。blind laneの他lane候補は直接・要約・検索index・cache・共有memory経由も拒否し、供給元のprovenanceを監査。制御できない外部sessionでは独立性/deliveryを未確認とする。AI結果から権限・承認・実行証跡を創作しない。

## 7. Manifestの再現性・変更影響
manifestDigestは既存canonical digest規則に従い、対象・scope・index/依存policy、必須根拠集合、各unitの原文/representation digest、順序、実際に提示するsegment、検索設定と未処理、prompt版、adapter、token予算、盲検policy、許可scopeを含む。本文の順序はpromptの意味を持つため集合としてソートしない。時刻やrequest IDなど意味に無関係な監査値は別管理。
依存逆引き unit/edge/queryScope/config/decision→manifest→attempt→候補：原文変更、参照関係変更、profile/clock/parameter変更、検索index更新により影響を再評価する。過去の検索が0件であっても関連範囲への新文書追加で無効化。無関係と証明できない変更はstale/unknown。旧snapshotは歴史として閲覧可、現行候補へ混ぜない。権限・policy変更時はcache hitでも再認可。完全一致cacheは収集結果の再利用候補であり、最新承認・外部実行・検証の代用ではない。再開時はv0.74のattempt/leaseとmanifest digestを照合し、会話要約のみで再開しない。

## 8. 出力の採用ゲート
targetKey、plan/manifest/attempt、snapshot/profileを照合。主張ごとに根拠unit・原文span・導出を検査し、実際の供給manifestに存在しない参照、旧版、同名別instance、必須raw欠落を検出。別の原文が必要なら次attemptへ。出力が未知を認めた候補は履歴に保持するが、未処理/needs_inputを処理済みまたは合格へ変換しない。no_finding_candidateは閉包・根拠チェックを経ても正式レビュー合格ではない。ステータス=eligible_candidate/needs_input/forbidden/stale/invalid_reference/incomplete/context_delivery_unverified等。eligibleは人レビューへの候補であり仕様正当性・完全性ではない。

## 9. Workbench仕様
対象原文／実際のAI参照資料／未供給・未解決資料の切替。根拠のクリックから左右比較ビュー、依存経路、版/構成へジャンプ。必須根拠総数（未知ならnull）、供給済み、未解決、未探索、任意省略、送信拒否、staleを別表示。検索0件と未検索、要約と原文、外部送信許可と閲覧許可を区別。ユーザーが根拠追加や分割を指示可能だが、必須解除は理由付きpolicy review。機密内容や全文promptを共有ログへ出さず、許可済みローカル監査画面に限定。

## 10. 受入基準・実装段階
CTX-X01〜08: 同名instance・profile混在、例外文欠落、条件unknown、循環、予算停止、未探索frontier、新文書による検索失効、要約のみの必須原文不足を検出。
CTX-X09〜15: 許可外送信、tool/history混入、盲検漏洩、原文命令の隔離、raw参照不存在、provider切詰め未確認、cache再認可を検査。
CTX-X16〜20: 独立gold資料集合との必須根拠recall/precision、根拠参照誤り、検索未走査率、token/費用・時間、再開と増分無効化の実測。分母・scopeを固定し、閉包対象外の資料漏れは別集計。初期目標は登録済み必須資料の欠落をeligibleにしないこと。数値性能は実測で決定。
合成参照テストは小さい正規化済み依存グラフ、提示集合、版・権限・供給状態の判定に限定。実パーサ/検索index、tokenizer、外部provider、原文命令対抗、DB・GUI・実RTL・独立goldの試験は未実施。正式schema/API/DDLは別途契約レビュー。
