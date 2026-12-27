# Parameter組合せ・構成差分契約 v0.55（EXT-118候補）
## 1. 範囲
44/92/10/35を補完。M2有限構成列挙、M3 elaboration/solver、M4 AI候補。schema v1不変。仕様上の合法性、RTL elaboration成功、検証実績を独立管理。
## 2. 型
VariantSpace {id,revision,componentRef,parameterRefs,constraintRefs,domainCompleteness,sourceAnchorRefs}。ParameterBinding {instanceRef,parameterRef,typeRef,value,origin,expressionRef,resolution}。originは92のdefault/instance_override/profile_override/derived。値は型付き正規表現、整数は精度損失のない10進文字列、bitvectorは幅と4-state値を保持。未解決はnullとreason、0にしない。ProfileIdentityはcompile profile、top、instance別採用値、依存ファイルdigest、tool/versionを含む。表示名や同じWIDTHだけで同一視しない。
## 3. 解決
宣言依存をtopological sortし循環を診断。override優先順位、型変換、$clog2、generate選択はSV frontendの解決結果を使用。仕様上のderived式は別評価し比較。localparamへの不正override、未解決package、型不一致、幅0候補を診断。SVの[-1:0]を単純に幅0とみなさない。legalStatus=legal/illegal/unknown、elaborationStatus=complete/partial/error/not_run。仕様合法でもRTL失敗は不整合候補、RTL成功でも仕様合法とは限らない。
## 4. 探索
有限軸は明示値集合または閉整数区間。制約を適用する前の直積、合法、非法、unknown、未探索を別集計。任意精度積、空軸は0、軸なしは空割当1件。依存parameterは独立軸に重複計上しない。prefix枝刈りは同じ承認済み制約で全拡張UNSATの場合のみ。非法構成もnegative build test候補として別保存。無限/未定義域は分母null。境界/default/非2冪/2冪前後/enable切替/制約境界を優先。pairwiseは全組合せ網羅の代替でない。budget/cursor/seed/順序を固定し再開時digest照合。
## 5. 構成差分
VariantDiff {leftScope,rightScope,alignmentRefs,changes,unresolvedRefs}。definition IDと構造化instance path、generate indexを照合し、一意でない対応は候補。追加/削除/型幅/接続/条件/資源容量/clock/reset/要求適用性/検証義務を比較。非選択generate枝はactive instanceに含めない。partial elaborationで未観測のinstanceを削除と断定しない。要求適用性はapproved predicateで評価しunknownを対象外にしない。
## 6. 証跡再利用
ReuseProposal {sourceEvidenceRef,targetProfileRef,obligationRef,dependencyClosureDigest,assumptionMappingRefs,proofRef,reviewRef}。同一入力digestの再表示と異profileへの証跡転用を区別。異profileは既定で未検証。幅/容量/境界/初期状態/観測/環境/adapterの同等性を義務単位で証明またはレビューする。単なる同一RTLやparameter非参照の表面的検索は不足。転用承認は元の実行profileを改変せず派生根拠として表示。実行coverageと推論coverageを分離。依存不明は再利用不可候補。
## 7. FIFO合成例
既存fifo.mdの保証対象は32x8のみ。WIDTH>=1、DEPTH>=1は拡張候補。仮軸WIDTH={8,32,64}, DEPTH={1,2,3,8,9}で15候補、現行保証対象1、残14は未承認拡張候補。addressWidth=max(1,ceil(log2 DEPTH)), occupancyWidth=max(1,ceil(log2(DEPTH+1)))。DEPTH=1では中間占有なし、DEPTH=3ではpointer 2→0、未使用符号3へのアクセス禁止。2冪でない場合の自然overflowをwrapとしない。幅計算は正整数のbit lengthで精度損失回避。これらは拡張候補の期待であり既存保証を拡大しない。
## 8. 検証生成
profile×requirement×acceptance×partitionを対象keyとする。境界値、generate両枝、異幅instance、制約違反、幅切詰め、資源数変更、構成固有reset/CDC、構成間影響を候補生成。同じパタンtemplateでも期待値はprofile別に具体化。未探索profileを合格にしない。
## 9. UI・性能
構成Matrix、合法性/ elaboration/義務/実行の独立列、左右階層差分、parameter採用値と出所、原文jump。巨大直積を全展開せずlazy列挙、依存索引、版固定cache、ページング。増分結果は全解析比較試験成立まで任意。正式schema/API/DDL未確定。
## 10. 受入
合成幅計算と有限直積の簡易確認のみ。実SV frontend、制約solver、証跡転用、独立gold、実装未済。
