# 55 UVM環境構造 v0.13

## 1. 適用範囲
P0。既存13,09の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: ComponentInstance, FactoryOverride, TlmConnection, ConfigBinding。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
静的class定義と実行時component階層を分離。env/agent/sequencer/driver/monitor/scoreboard、active/passive、factory override、config_db、virtual interface、analysis portを索引化。動的構築はrun manifestから補完し、未取得ならunknown。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
階層ツリーからclass定義、build/connect phase、TLM両端、関連checkpointへ移動。仕様を左、選択コードを右に固定。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
同じagent classの2 instanceを区別。factory override後の実型を静的型と混同しない。monitor接続欠落を検出し、動的接続不明は断定しない。
- V55-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V55-AT-02: 欠落・不一致・不明状態を区別。
- V55-AT-03: 原文、コード、検証証跡へ双方向移動。
- V55-AT-04: 異snapshot/profileの証跡を混用しない。
- V55-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 型と索引
UvmClass {id,qualifiedName,baseClassRef,sourceAnchorRefs,roles[]}。ComponentInstance {id,runId,pathSegments,declaredClassRef,actualClassRef?,parentRef,activeMode?,constructionAnchorRefs,quality}。FactoryOverride {requestedTypeRef,replacementTypeRef,instancePattern?,registrationOrder,sourceAnchors,observedRunRef?}。ConfigBinding {fieldName,scopePattern,valueType,valueRef?,setAnchor,getAnchor,observedResolution?}。TlmConnection {fromPortRef,toPortRef,transactionTypeRef,connectAnchor,observedRunRef?,quality}。
静的class、静的構築候補、実行時階層は別集合。runIdのない候補を実際のcomponentにしない。virtual interfaceは型、instance binding、config取得の根拠を別保持。
### 9.2 解析と検査
13のL1/L2からclass/phase/sequence/task/fieldを索引。build_phase/create、connect_phase、factory登録・override、config_db set/get、analysis_port/export/impを個別spanにする。静的に一意でないfactory/configは候補集合を返す。実行時manifestがあれば同一runの実型・接続を照合。情報不足でmonitor未接続と断定しない。接続の型不一致、必須monitor未観測、checker未到達を別診断。
### 9.3 検証パタンへの対応
setup/stimulus/observe/check/coverの役割ごとにTraceを作る。sequence名一致では不足。driverで実際のhandshakeを確認する範囲、monitorのsample時点、scoreboardの比較関数・期待生成を個別checkpointへ。active/passive構成差、factory override差はprofile/runに依存する。
### 9.4 GUI
階層ツリーを静的/実行時タブで切替、実行時情報はrun選択必須。選択componentの宣言型/実型と接続先、phase、関連checkpointを表示。左の仕様原文を保持して右コードへ移動。未解決接続は候補表示。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- UVM-D01: 同classの2 instanceを別pathで表示。
- UVM-D02: factory override後の実型と宣言型を別表示。
- UVM-D03: 静的config候補を実行時確定扱いしない。
- UVM-D04: monitor接続欠落と取得不足を区別。
- UVM-D05: checkerの比較箇所とsequence刺激を別リンク。
- UVM-D06: 異runのcomponent階層を混用しない。
