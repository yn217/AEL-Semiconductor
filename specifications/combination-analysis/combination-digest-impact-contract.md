# 評価Digest・変更影響・承認失効詳細 v0.30（REV-02C候補）

## 1. 目的と境界
10/19/24/33–36およびv0.26–29の補足。ケースID、評価内容、承認、実行証跡を別管理する。既存正式schema/APIを変更しない。M2は手動カタログと有限列挙。RTLの自動意味同値判定はM3以降。以下のdigestは新規候補専用で、既存Review/EvidenceRunのdigestを無断置換しない。

## 2. Digestの階層
|名前|入力|用途|
|---|---|---|
|rawDigest|原ファイル生byte|改版検出|
|recordDigest|正本全フィールド|書込CAS・履歴|
|meaningDigest|型別意味射影|依存変更検出|
|scopeDigest|対象identity・profile・依存閉包・規則版|CaseAssessmentの有効範囲|
|evaluationDigest|scopeDigest・期待・根拠・有効判断・評価器版|セル/ケース評価|
|approvalDigest|対象meaning/evaluation digest・承認scope・根拠|Review対象|
|executionDigest|checker/test/RTL/build/tool/config/stimulus/期待の実行入力|証跡照合|

snapshot IDは照合・履歴に保持するが意味digestへ無条件に混ぜない。raw変更と意味変更を分離する。実行証跡の現行性は既存19/55–66に従い、意味digest一致だけでは再実行不要と判断しない。

## 3. 正規化
digest入力は [algorithmVersion,purpose,payload] のUTF-8 compact JSON。SHA-256小文字64桁。purposeは meaning/scope/evaluation/approval/execution のいずれか。object keyはUnicode scalar昇順、配列は原則順序維持、明示集合だけcanonical byte順に整列。重複ID・重複JSON keyは事前拒否。文字列はUnicode正規化しない、未対応surrogate拒否。数値は安全整数のみ、負ゼロは0、任意精度整数は型付き10進文字列。浮動小数点・NaN・Infinityは本候補対象外。欠損とnullを区別。未知フィールドはschema段階で拒否。algorithmVersion="COMB-DIGEST-1"。版変更時は旧digestを保存し再評価を要求。

## 4. 型別意味射影
共通保持: schemaVersion,kind,id,profileId,sourceAnchorRefs。共通除外: title,owner,revision,lifecycle,baseSnapshotId。lifecycleは別途有効性ゲート（deprecated/未承認を有効扱いしない）。未知型はdigest未確定。
|型|追加保持フィールド|
|---|---|
|DecisionTable|componentRef,instancePath,axes,outputs,rules,domainConstraints|
|OperationDefinition|componentRef,instancePath,resourceRefs,phases|
|InteractionCase|componentRef,instancePath,domainRef,occurrences,relations,resourceRelations,initialConditions,steps,expectations,resourceBindings|
|DomainDefinition|componentRef,instancePath,clock,edge,clockKind,resetRefs|
|ResourceDefinition|componentRef,instancePath,resourceKind,identityAxes,domainRef|
|ObservableDefinition|location,domainRef,valueType,role,allowedPhases|
|ExplorationPlan|tableRefs,operationRefs,interactionRefs,relationKinds,maxArity,maxCases|
|GapRecord|gapKind,targets,requirementRefs,searchScope,reason,assumptions|
|CaseAssessment|target,axis,value,scopeDigest,previousAssessmentId,reason|
|GapAction|共通除外以外の全フィールド（対象版・前任・再評価参照を含む）|

Plan.inputDigestは計算結果であり自己参照しない。sourceAnchorRefsはID集合。resourceRefs/resetRefs/tableRefs/operationRefs/interactionRefs/allowedPhases/relationKinds/requirementRefsも集合。その他の入れ子配列はv1では保守的に順序保持。表示順だけの変更はUI layoutに保存し正本を変更しない。正本の配列順変更は意味変更候補となり得る（将来の細粒度正規化課題）。入れ子label変更もv1では保守的に再確認。semanticKeyの同一性とは別。

## 5. 依存閉包
ノードキー=[kind,id,fieldId|null,profileId]。依存辺は consumer→provider、roleと必須性を保持。対象ごとに以下を収集。
- DecisionCase: table全体、選択partition、output観測点、規則/根拠、component/profile。M2は全表依存とし非該当規則変更でも保守的に再評価。
- InteractionCase: operation/phase、domain、resource/座標、observable、condition/stimulus/expectation、obligation、component/profile。
- Gap: 対象case/table/requirement、検索対象artifact一覧と検索条件、取得不能資料、assumption、診断規則版。
- Assessment: targetのscopeDigest。自身および承認結果をscopeに含めない。
- Plan: 対象catalog/table/caseの意味閉包、列挙規則版、範囲、予算。実行開始時固定。
- Evidence: 既存実行manifest、checker、RTL/include/package/define/parameter、tool設定、pattern/checkpoint。組合せ評価から自動PASSを作らない。

Anchorは一意解決された構文/原文意味fingerprint、所属artifact・scope・profile・fingerprint版を含む。行番号・byte位置は除く。Markdown本文の意味同値をAIで確定しない。原文範囲の内容変更は再確認。未解決/曖昧/partialは必須依存不成立。profileは有効設定全体と参照入力を含み、profile名一致だけでは不足。

## 6. 計算手順と循環
1. S1–S4で正本、参照、anchorを検証し、意味射影を作る。
2. 対象ごとにvisited集合で依存閉包を収集。各ノードの局所meaningDigestを計算。依存digestを再帰的に局所digestへ混ぜない。
3. 閉包を nodeKey順、辺を[fromKey,toKey,role,required]順で整列。scope payload=[targetIdentity,profileMeaningDigest,ruleVersion,nodes,edges]。nodes=[nodeKey,localDigest]の配列。
4. Review/Assessment/GapActionの履歴辺は別グラフ。履歴循環・分岐はREV-002。一般の依存循環はvisitedで有限化し、禁止される階層/履歴循環だけをエラーとする。
5. scope確定後に有効Assessmentを照合。evaluation payload=[scopeDigest,expectationProjection,anchorMeaningRefs,effectiveAssessmentRefs,evaluatorVersion]。assessmentRefsはIDと意味digestと有効Review IDの集合。未承認候補は除外し、判定unknownを明示。
6. approval payload=[targetKind,targetId,scopeDigest,evaluationDigest|null,approvalScope,reason,anchorMeaningRefs]。承認自身のID・日時を入力に含めない。
7. GapAction承認は対象Gap意味digestと前任head、再評価digestを照合。Gapのscopeに自身の処置結果を入れない。

必須依存欠落・上限打切り・解析失敗時は digest=null、status=unknown/blocked、missingKeysと理由を返す。部分hashを確定hashとして保存しない。旧有効digestは履歴として保持。承認状態はdigestだけでなく既存Reviewの有効性と権限を確認する。

## 7. 影響伝播
before/afterのノード・辺・局所digestを比較し added/removed/meaning_changed/location_only/metadata_only/unresolved に分類。逆依存辺の和集合を辿る（削除辺を見失わない）。各対象に rootCause、path、before/after digest、必要処置、certainty を返す。複数原因は全件保持、経路は最短の代表と代替原因件数を表示。既定上限は100000ノード、500000辺の候補値。超過時complete=false、未探索範囲を明示し対象外と断定しない。
|変更|評価|承認|証跡|
|---|---|---|---|
|一意なRTLアンカー位置移動のみ|維持可能|既存10の条件で維持|実行manifest別判定|
|期待値変更|再評価|stale|関連checkpoint再照合|
|partition意味変更|新ID/置換・再評価|stale|関連case再照合|
|clock edge変更|再評価|stale|時点依存証跡再照合|
|Bank座標範囲変更|再評価|stale|対象資源再照合|
|checkerのみ変更|仕様評価維持可能|checker関連Review再確認|stale|
|別profileの変更|依存がなければ維持|同左|同左|
|必須anchor欠落|unknown/blocked|現行有効扱い禁止|根拠欠損|
|新規未承認Assessment|既存有効判定維持|候補のみ|変更なし|
|有効Assessment変更|再評価|対象評価Review再確認|適用分母再集計|

## 8. 永続化・API・GUI
派生索引候補: dependency_node(snapshot,profile,nodeKey,localDigest,status)、dependency_edge(snapshot,profile,consumerKey,providerKey,role,required)、digest_result(snapshot,profile,targetKey,purpose,digest,status,algorithmVersion)、impact_item(beforeSnapshot,afterSnapshot,targetKey,causeKey,reason,certainty)。実DDL/APIは次工程。逆引きindexはproviderKey、対象lookupはtargetKey。世代公開前に全再構築との一致を確認。
GUIは変更前後、原因、経路、必要処置を表示。staleとFAILを別表示。古い証跡を削除しない。承認操作はexpectedSnapshotId/expectedDigest/expectedHeadをCAS照合。再評価中は旧結果に旧版ラベル、現行集計へ混入禁止。探索runは固定入力で履歴保持し、意味変更時に現行runとして再開しない。

## 9. 受入・未決
固定シナリオは tests/contracts/combination-digest-impact-cases.json。正式schema/API/DDL、実装、独立oracle、既存digestとの移行、性能上限の実測は未完了。本文はレビュー候補。scopeの保守的な全表依存と配列順保持は設計上の選択であり、過剰な再評価を許容する代わりに見逃しを抑える。

## 候補実装の範囲

`combination_impact.py` は型別意味射影、正規化、依存閉包と変更前後の逆依存探索を提供する。入力の型・参照・anchor意味fingerprint・profile設定の検証は呼出側が行う。閉包が不完全な場合はdigestを返さない。経路は親参照で保持し、表示時に `impact_path` で復元する。探索上限に達した結果は `complete=false` と未処理の原因を返す。

`python -B -m unittest discover -s tests -p test_combination_impact.py` で固定入力、循環、削除辺、複数原因、打切りを確認する。正式loader、承認・証跡判定、索引公開、API・画面への統合と独立oracleは未完了。
