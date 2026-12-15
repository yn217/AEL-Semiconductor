# 仕様・RTL双方向意味比較契約 v0.45 (EXT-104)
## 範囲
84/89/92とv0.43/44を補完。M3の型付き比較、M4のAI候補。RTLを仕様正本にしない。L1構文のみでは意味一致を確定しない。
## 入力と対応
ComparisonScope {snapshotId,profileId,specDigest,rtlDigest,elaborationDigest,mappingDigest,assumptionDigest,observableRefs,initialStateRef,bound,engineVersion}。Mapping {observableRef,instanceRef,symbolRefs,bitMapping,typeRef,domainRef,phase,validCondition,transform,sourceRefs,reviewRef}。抽象状態は明示関係で対応し内部レジスタ名の一致を要求しない。幅/符号/4-state/時点/単位の変換は承認必須。未解決mappingはunknown。
## 二方向の対象台帳
ForwardTargetは要求×適用条件×観測義務、ReverseTargetは実装由来effect×guard×観測対象。独立列挙し対応は多対多。RTLの内部実装詳細は外部契約に影響しないことを確認してinternal_detail候補とする。仕様にない動作を即RTL不具合としない。未取得資料はincomplete_search。既存TargetKey/GapRecord/Reviewを再利用。
## 比較モデル
同一の入力履歴、初期状態関係、環境仮定A、観測射影で仕様許容関係 S と RTL 関係 R を比較。仕様が部分的なら定義済み領域 D と未定義領域を分離。Aと初期関係の充足性を先に確認。A AND D AND R AND NOT S のSATは違反候補。仕様が必須とする受付/応答/進行は別義務として検査し、Rが空のため包含が自明になることを禁止。S AND NOT R は仕様許容選択の未実装候補であり、許容選択すべての実装が要求されるとは限らない。隠れ状態は観測射影後に比較し、同じ内部変数名で結合しない。非決定性、量化、liveness未対応はunknown。bounded UNSATは指定範囲のみ。SAT witnessの到達性は初期状態からのtraceで確認し、局所SATと区別。
## 実装抽出
elaborated processのguard、優先、blocking/NBA、保持、reset、bit slice、複数driverを抽出。未解決blackboxや動的indexを無断で定数化しない。前後状態と外部handshakeを分離。仕様のdon't careは明示された観測範囲だけに適用し、未定義とは区別。環境違反は別軸。
## 判定
forward: scoped_match/diff_candidate/unknown/incomplete_search/not_applicable。reverse: specified/internal_detail_candidate/no_spec_found/conflict_candidate/unknown/incomplete_search。両軸を別集計し、未評価やstaleを一致に含めない。Result {targetKey,scopeDigest,direction,status,reason,sourceRefs,rtlSpans,witnessRef,proofRef,limitations}。反例は入力、pre/sample/post、期待、実測、最初の相違edge、仮定、boundを保存。solver生成波形と実測波形を区別。
## AXI Write Arbiter例
REQ-AWA-003: AW未送信中はW受付なし。REQ-AWA-004: WLAST提示のみで解放しない。REQ-AWA-005: B受付前に新AW受付なし。仮想変異としてearly W受付、WLAST stallでRESP遷移、最終W受付でIDLE遷移を比較する。合法環境に限定しLEN/LAST不一致回復はTBD。REQ-AWA-006の公平性は有限完了仮定付きで絶対cycle上限を作らない。実RTLが存在するとの主張ではない。
## UI/API/性能
仕様/RTL左右比較に方向filter、条件差、観測mapping、反例timeline、根拠jump、未解析範囲。既存proposal/reviewとsnapshot固定APIを再利用、正式endpoint/DDL未確定。cacheはscopeDigestとengineVersion、変更影響で無効化。独立targetを並列化、timeoutはunknown、cursor永続化。AIによる修正は別proposal。
## 受入
正常対照と変異を対で確認。局所真理値比較と実RTL/formal実行を区別。独立gold、正式schema、solver、RTL実行未済。
