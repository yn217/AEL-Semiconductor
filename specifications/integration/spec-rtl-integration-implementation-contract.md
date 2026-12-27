# STR-08 仕様・RTL連携統合実装契約（候補）
STR-01〜07を統合する。既存 api/openapi.json の13 path、db/index-v1.sql の12 table、schemas/record.schema.json を確認した上での追加案。既存正式契約を置換しない。採用時は互換性レビューとCRを要する。
## 1 責務
Core: 原文読込、意味IR、SV parser adapter、依存索引、検索、変更解析。Workbench: 表示・選択・下書き・レビュー。永続正本/承認履歴と再生成可能索引を分離。SQLite indexは正本でない。AI交換は任意、外部送信は明示操作。ローカル同一origin、loopback既定、既存認証/権限を維持。
## 2 データモデル候補
semantic_atom(snapshot_id,profile_id,atom_id,requirement_id,role,ir_json,source_digest,review_ref); rtl_fragment(snapshot_id,profile_id,fragment_id,artifact_id,scope_id,kind,fingerprint,analysis_level); semantic_span(owner_kind,owner_id,ordinal,artifact_id,start_byte,end_byte,digest,span_kind); rtl_symbol(snapshot_id,profile_id,symbol_id,qualified_name,type_json); rtl_access(fragment_id,symbol_id,mode,range_json,certainty); rtl_dependency(edge_id,from_id,to_id,kind,guard_json,certainty,temporal_boundary); term_binding(term_id,symbol_id,scope,profile_id,review_ref); semantic_trace_ref(trace_id,atom_id,fragment_id,role,group_id,necessity); search_run(run_id,index_digest,query_digest,budget_json,completeness); search_candidate(run_id,candidate_id,rank,features_json,unknowns_json); change_impact(change_id,affected_ref,action,paths_json,certainty); ai_exchange(request_id,request_digest,response_digest,validation_state,review_ref)。すべてsnapshot/profileに直接または複合FKで拘束。semantic_spanの多態参照は型別子tableまたは共通owner registryでFK保証、実DDL採用時決定。既存trace/anchor/anchor_spanを再利用し承認正本を二重化しない。候補・索引から承認を生成しない。
## 3 索引
複合index(snapshot,profile,qualified_name)、fragment artifact/span、access symbol/mode、dependency from/to/kind、trace atom/fragment、impact affected_ref、candidate run/rank。FTSは原文・用語・identifier検索補助、byte spanは原文から取得。JSON内検索が頻出する属性は正規化。FK有効化、半開spanとbyte長検査、重複ID拒否。旧版索引は読み取り専用。
## 4 API追加案
既存GET /api/v1/trace, /search, /source, /documents, /entities を互換維持。候補path:
GET /api/v1/semantic/atoms?requirementId=... ; GET /api/v1/semantic/fragments/{id}; GET /api/v1/semantic/dependencies?fragmentId=...&direction=... ; POST /api/v1/semantic/search-jobs ; GET /api/v1/semantic/search-jobs/{id}/candidates ; POST /api/v1/semantic/impact-jobs ; GET /api/v1/semantic/impact-jobs/{id}/results ; POST /api/v1/semantic/ai-requests ; POST /api/v1/semantic/ai-responses ; POST /api/v1/semantic/jobs/{id}/cancel。既存 /proposals,/reviews に意味関連下書き/承認を統合する案、正式型追加は別CR。既存 /jobs/{jobId} を状態参照に再利用。GETは正本変更禁止。POSTの副作用・権限・冪等性を明示。
## 5 共通契約
RequestContext={projectId,snapshotId,profileId,indexDigest,requestId}。更新はexpectedRevisionとidempotencyKey必須。Response={context,data,diagnostics,completeness,nextCursor}。completeness=complete/partial/unknown、打切り理由/frontier保持。cursorは固定snapshot/query/orderに拘束、期限切れ再検索。400形式、404対象なし、409版/競合、422意味参照不正、503索引未準備を候補とし既存error envelopeに合わせる。権限エラーは既存規則。エラーと空結果を区別。
## 6 更新・公開
原文snapshot固定→staging解析→FK/span/digest検査→索引seal→現行pointer CAS→通知。旧索引を破壊せず失敗時現行維持、旧版表示を明示。依存閉包不明は全profile再解析。承認は正本transactionで保存し索引再公開とは別、receiptとpending index状態を表示。競合・中断・再試行で二重承認禁止。既存work DB契約と整合確認。
## 7 GUI操作契約
仕様選択→atoms取得→既存trace取得→候補検索job→候補一覧→source精密span→下書き→review。RTL起点も同じtrace ID。変更レビューはimpact job→旧新diff→影響対象→再レビュー。AI dockはrequest生成→範囲確認→手動copy/export→response import→検証→人の判断。全非同期応答はselectionToken/snapshot/profile/indexDigest照合。左右/上下、右/下dock、pin、履歴、直接線最大3本。スクロールのみで選択変更しない。既存03/07の複数候補自動jumpとの差は正式採否事項。
## 8 性能・安全
既存03の10k要求/50kリンク/1M RTL行、p95操作1.5s、cached選択150ms、uncached 10k行500msを維持する目標。候補page初期20、上限はSTR-03/04、仮想化、source範囲取得、解析worker、cancel、cache keyはsnapshot/profile/index/parser/algorithm/dictionary/query digest。cache hitで版照合を省略しない。SQL parameter binding、path traversal拒否、HTML escape、外部送信確認、ログ機密除外。Windows10/Linuxで計測、未計測。
## 9 実装順
I1 既存契約差分/ADRとfixture固定、I2 読取専用atom/fragment/span/index、I3 依存探索と候補検索、I4 実fixtureの左右比較/関連線、I5 手動proposal/reviewと競合、I6 AI手動交換、I7 変更影響、I8 benchmark/性能/障害試験。各段で独立期待値、実行ログ、版を記録。I1前に正式Schema/API/DDL変更を承認しない。
## 10 受入候補
STR8-01 既存13path互換、02 旧record互換、03 FK、04 profile隔離、05 byte span、06 GET非変更、07 cursor固定、08 stale response、09 job cancel、10 冪等、11 CAS、12 publish失敗、13 receipt、14 cache invalidation、15 部分解析、16 左右比較、17 上下比較、18 逆引き、19 直接線、20 AI取込、21 変更影響、22 Windows/Linux、23 大規模性能、24 機密/escape、25 migration rollback、26 独立gold評価。未実行。
## 11 残件
STR-01〜08の候補文書登録は完了予定だが正式採用、既存契約との全条項突合、JSON Schema/OpenAPI/DDLの具体化、fixture/gold、製品実装、実測は未完。G0〜G7の正式判定を変更しない。
