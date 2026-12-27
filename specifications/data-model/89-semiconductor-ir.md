# 89 半導体共通IR詳細 v0.16

## 1. 範囲
P0。12/13/19/35を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: DesignUnit, Instance, Port, Signal, Expr, Operation, Resource, Domain, SourceAnchor。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
仕様意図、構文、elaborated構造、実行証跡を別レイヤに保持。instance pathとdefinition IDを分離。型は幅、符号、4-state、配列、単位、domainを持つ。未知型を暗黙補完しない。

## 4. 処理・異常系
参照整合性→型検査→階層検査→原文対応→正規化。正規化前の原文と変換根拠を保存。循環は接続グラフでは許容し、階層包含では拒否。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-89-01: 同一moduleの2 instance、異parameter幅、部分slice、未解決blackboxを区別。
- SYS-89-02: 異snapshot/profileの混用を拒否。
- SYS-89-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-89-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. M3 IR詳細契約（v0.19、レビュー案）
### 8.1 レイヤと所有権
Intent: 承認可能な仕様上の型・動作・制約。Syntax: parserが生成した構文と原文位置。Elaborated: 特定profileの展開結果。Evidence: 実行観測とその由来。異なるレイヤの同名レコードを上書きしない。対応は既存Traceまたは明示的MappingCandidateで表現し、構造一致を機能一致とみなさない。M2の33〜36の手動データを入力として再利用するが、MVPのschema v1に混入させない。
### 8.2 共通レコード
|field|型|制約|
|---|---|---|
|id|string|レイヤ内識別子。正本IDと解析IDを区別|
|kind|enum|下記のノード種別|
|layer|enum|intent/syntax/elaborated/evidence|
|snapshotId/profileId|string|解析結果は必須。異版参照禁止|
|origin|object|adapter名、版、inputDigest、sourceSpans、生成理由|
|quality|enum|complete/partial/unsupported/unresolved|
|diagnosticRefs|ID[]|品質低下理由への参照|
構造化正本は19の承認規約を適用。parser出力には承認フラグを付与しない。解析IDはsnapshot内の識別子であり永続アンカーを置換しない。
### 8.3 ノード型
|kind|必須フィールド（共通項以外）|検査|
|---|---|---|
|DesignUnit|name, unitKind, declarationRefs, parameterRefs, portRefs|module/interface/package等を識別|
|Instance|definitionRefまたはunresolvedReason,parentRef,pathSegments,parameterBindings|親循環禁止、profile固定|
|Port|ownerRef,name,direction,typeRef,domainRefs|input/output/inout/ref、未対応は明示|
|Signal|ownerRef,name,typeRef,storageKind|net/variable/parameterを区別|
|Type|typeKind,widthState,signedness,logicStates,dimensions|12の型体系。未評価幅はnull＋理由|
|Endpoint|instanceRef,portOrSignalRef,selection|whole/packed_slice/unpacked_index/dynamic|
|Connection|sourceEndpoints,targetEndpoints,bitMapping,conversion,sourceSpans|幅変換と方向を保持|
|Process|ownerRef,processKind,eventRefs,assignmentRefs|comb/ff/latch/continuous等|
|Assignment|targetRef,exprRef,guardRefs,updatePhase,processRef|blocking/NBA/continuous区別|
|Domain|domainKind,signalRef,edge,relationRefs|clock/resetを区別。未確認はunknown|
|Operation|phaseRefs,resourceRefs,guardRefs,effectRefs|仕様意図由来。34を参照|
|Resource|ownerRef,resourceKind,identityKeys|bank/entry/VC/queue等|
|Dependency|fromRef,toRef,kind,certainty,guardRefs|data/control/connect/clock/reset|
Typeのpacked dimensionはleft/rightを保持し幅=abs(left-right)+1。複数packed次元は積。unpacked次元は要素数と添字方向を別保持。widthState=known/unknown/unsupported。known幅は正整数を10進文字列で表現可能とする案。width=0はエラー。
### 8.4 接続と依存
bitMappingはsegment列 {sourceEndpointId,targetEndpointId,sourceLsbOffset,targetLsbOffset,length,order}。offsetは宣言添字でなく正規化したLSB基準、宣言範囲への逆変換を保持。order=forward/reverse。sign_extend/zero_extend/truncate/castは別conversion nodeとし、元の接続幅と変換後幅を失わない。動的selectは範囲候補とcertainty=conservative/unknownを保存。inoutやresolved netを単一driver前提にしない。複数driverはnet型・条件を示し診断候補とする。
### 8.5 検査・索引・更新
1. 形式と参照を検査し不正ノードを隔離。2. parent/definitionを解決し階層循環を検出。3. 型・次元・parameter解決を検査。4. endpointとsliceを検査。5. read/write/control依存を構築。6. 原文spanを照合。7. 完成snapshotを原子的公開。部分結果はqualityとaffected scopeを明示。逆引き索引はdefinition→instances、instance→ports、signal→drivers/loads、artifact/span→nodes。依存循環はSCC等で表現し無限走査を防ぐ。増分更新は依存closureを再解析し、結果同値を全再解析と比較する。旧snapshotは読取専用。
### 8.6 受入
IR-D01 定義を共有する2 instanceの幅を区別。IR-D02 [7:0]と[0:7]の添字変換。IR-D03 連結、部分slice、符号拡張。IR-D04 動的indexの保守的依存。IR-D05 親循環拒否、信号循環保持。IR-D06 blackboxのunknown幅を0にしない。IR-D07 原文spanを持たないgenerated nodeの明示。IR-D08 増分結果と全再解析の一致。
