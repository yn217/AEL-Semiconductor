# v0.92 DB・DDL統合契約（候補）
db/index-v1.sql、combination-index-candidate.sql、combination-work-state-candidate.sql、94、EXT-154、v0.90/91を照合。既存DDLを変更しない。XREV2-003/011/014の解決候補であり閉鎖ではない。

## 1. 所有権と版
原本/sidecarは正本、snapshot manifestは固定入力、index DBは再生成可能、work DBは永続実行台帳、publication journalは永続変更台帳、historyは後続の追記台帳。キャッシュは破棄可能。各DBのuser_versionとapplication_idを独立管理する候補。index v1、combination index v2候補、work v1候補を維持。正本schemaVersionとDB版を混同しない。
現行DDL棚卸し: index 12通常table（snapshot, record, artifact, anchor, anchor_span, trace, trace_anchor, pattern_checkpoint, obligation, checkpoint_obligation, evidence_result, diagnostic）とFTS5 search_fts。追加index 9 table（comb_record, comb_table, comb_case, comb_case_cell, comb_operation, comb_interaction, comb_occurrence, comb_pair, comb_gap）。work 5 table（exploration_run/item/attempt/dependency, work_request）。FTS内部shadow tableは論理数に含めない。
追加10 kindの正確な名称はcomb_record CHECKを参照。v0.90の未確定4 kindはDomainDefinition, ResourceDefinition, ObservableDefinition, CaseAssessmentと照合できた。正式schema承認は別。

## 2. 検出したDDL契約不足
ST-01 anchor_span.artifact_idと親anchor.artifact_idの一致はFKだけでは保証されない。Core検査と故障fixture。
ST-02 record.kindとartifact/anchor/trace/obligation等の専用表のkind整合はCore検査。
ST-03 comb_recordのkind/revision/digest/jsonと親recordの一致はCore検査。二重正本化禁止。
ST-04 evidence_resultのstatus/freshness/provenanceは自由TEXT。既存schemaと射影の照合が必要。
ST-05 search_ftsはsnapshot FKなし。世代破棄時の明示削除と孤立検査。
ST-06 work_requestはproject_idとrun_idのproject一致をFK単独では保証しない。Core検査。
ST-07 exploration_dependencyは自己辺を拒否するが多頂点循環を防がない。DAG検査。
ST-08 requestIdのproject一意性はwork DBとpublication journalを跨ぐため個別PKだけでは不足。共通予約台帳案。
ST-09 plan revision一意制約はsnapshot/profileを含む。planのscope固定とrevision再利用禁止をCoreで検査。
ST-10 SQLite INTEGERのrevision/attemptはwire安全整数上限をCoreで検査。ordinal/countは既存TEXTを維持。
これらは静的DDL比較で見つけた制約不足であり、実装不具合の再現ではない。

## 3. 公開モデル
候補: project-local管理領域に immutable generation、manifest、publication journal、head pointer。管理対象sidecarの複数ファイル変更は世代単位で公開。外部編集可能なGit working tree全体の原子性は保証しない。外部変更を入力manifest再照合で検出し新snapshotへ。管理世代とGit同期の正本境界はDEV-001で確定するまで実装採用不可。
generation manifestはproject/profile/schema/parser、全artifact相対path/digest、sidecar digest、index generation、complete/partial、診断参照を保持。snapshot IDは意味入力に基づき、index generationは物理構築版。再索引で同じsnapshotでもcursor世代が変わり得る。
公開は同一filesystem内のhead切替を候補とする。Windowsのopen handle、rename/replace、flush、電源断耐性を実測。複数renameを原子的と称さない。保証できないfilesystemはread-onlyまたは明示停止下の復旧方式。

## 4. 永続台帳の論理DDL候補
publication_request(project_id,request_id,actor_binding,action,request_digest,state,transaction_id,response_json,error_json) PK(project_id,request_id)。
publication_tx(transaction_id,project_id,base_generation,target_generation,base_digest,target_digest,state,manifest_ref,created_at,updated_at)。
generation_registry(project_id,generation_id,manifest_digest,state,storage_ref)。
generation_pin(project_id,generation_id,owner_kind,owner_id,reason,expires_at) 複合PK。
publication_outbox(transaction_id,event_kind,event_key,payload_digest,payload_ref,delivery_state) 一意event_key。
index_apply_checkpoint(index_generation,source_run_id,source_watermark,input_digest)。
最初の5表は永続、最後は派生DB。既存work_requestを削除せず共通予約との関連を持つ候補。cross-DB FKを仮定しない。共通予約→各所有DBの冪等実行→結果照合で完結。予約後の障害は所有DBの記録を照合し不明なら停止。正式SQL/型/移行は未作成。

## 5. 更新プロトコル
1 認可、project lock、request予約、既存結果照合。
2 head/expectedSnapshot/revision/digest CAS。read/write setを固定。
3 intent永続化、容量確認、同一filesystem staging、正本候補生成。
4 schema/参照/意味検査、原本再照合、派生index構築、manifest検証。
5 validatedを永続化し必要ファイルをflush。publishing記録。
6 head切替を実施し実体を再読取。旧headまたは新head以外は隔離。
7 committed/result/outboxを永続化。履歴配送は冪等。成功応答はここ以降。
旧snapshot readerはpinした世代を使用。書込中に新旧混在を読まない。履歴必須記録のintentを保存できない場合は公開前拒否。公開後の障害はrollbackを推測せず復旧する。

## 6. Crash recovery表
|停止点|起動時判断|処置|
|---|---|---|
|予約前|記録なし|通常新規要求|
|予約後・staging前|旧head|未実行確認後再開/取消|
|staging途中|旧head|未検証世代隔離|
|validated後|旧head|digest/CAS再確認後公開候補|
|publishing途中|旧head|外部変更確認、再公開または取消|
|head切替後|新headかつmanifest一致|commit/resultを復元|
|head不明/破損|照合不能|recovery_required、書込停止|
|commit後応答消失|結果台帳一致|同一requestに元応答|
|outbox配送途中|event key照合|冪等再配送|
公開済み変更を未実行と扱わない。未知結果の外部EDA操作を自動再実行しない。復旧記録は履歴へ追記。

## 7. 索引と検索
既存snapshot先頭の複合PK/FKを維持。ID完全一致→symbol→FTS5 trigram→短文字制限検索。anchor_spanは半開区間start<queryEnd AND end>queryStart、点はstart<=p AND p<end。byteとUnicode座標を混同しない。span_lookupの実行計画と候補走査数を測定、必要時interval/R-tree候補（精度検証必須）。
trace双方向、obligation_requirement、checkpoint_obligation逆引き、evidence_resultのcheckpoint逆引き、comb_cell_state、comb_pair_lookupを実測。後二者以外の追加索引候補: checkpoint_obligation(snapshot_id,obligation_id,pattern_id,checkpoint_id)、evidence_result(snapshot_id,pattern_id,checkpoint_id,evidence_id)、anchor(snapshot_id,artifact_id,anchor_id)。既存索引との重複・書込コストをEXPLAIN QUERY PLANで確認して採否。
FTS snapshot filterはUNINDEXEDのため世代横断候補増大を測定。世代別DB分離を優先候補。巨大ordinalはlength→binary文字順、INTEGER/REAL cast禁止。全組合せ実体化禁止、有限予算・遅延列挙・疎matrix・distinct集計。未生成は未生成として表示。

## 8. SQLite運用
全接続foreign_keys=ON、parameter bind、json_valid、対応SQLite/FTS5を起動検査。単一writerと短transaction、readerは固定世代。work/journalのWALとsynchronous=FULLは耐久性候補、実環境測定。派生indexの構築設定は別、公開前integrity_check/foreign_key_checkと意味検査。WAL使用中のDB本体だけコピー禁止。backup APIまたは検証済み停止手順。busy timeout、checkpoint、容量上限はスパイクで決定。長時間readerによるWAL増加を監視。ネットワークFSは未検証で既定非対応。

## 9. 増分・作業DB
入力digestと依存閉包、負の検索依存を追跡。依存不明は全再構築。work outputは正本ではなく永続実行結果、採用済みsidecarとは別。lease/CAS/attemptを既存契約通り維持。作業結果→派生索引はwatermark付き冪等反映、遅延中はpartial。全量と増分を意味射影で比較しDBバイト一致を要求しない。index破損からの再構築でwork/journal/historyを消さない。

## 10. 保持と移行
現行+直前を最低保持し、run/export/history/readerのpinを追加。pin参照中の世代は削除禁止。期限だけで実行中pinを解放しない。容量不足時は新規作業を拒否し理由表示。GCはmark→参照再照合→隔離→削除、外部原本削除禁止。
94のdry-run→backup→staging→検査→公開を継承。派生DBは新規再構築、永続DBは版別変換・backup・復元試験。未知新版はread-write拒否。意味変更で旧承認/証跡を自動復活させない。downgradeは互換確認済みexport/restoreのみ。

## 11. 性能と受入
暫定fixture: 10万record、100万trace、10万case、100万work itemを個別および混合測定。warm先頭ページp95 300ms、UI100msは候補。cold start、peak RAM、DB/WAL容量、index build、増分更新、crash recoveryを別計測。ハードウェア、SQLite版、cache条件、分布、試行数を記録。未計測。
DB-U01〜36: 01既存DDL互換、02追加DDL新規構築、03FK有効、04kind不一致、05anchor artifact不一致、06親子digest不一致、07孤立FTS、08異project run、09DAG循環、10巨大ordinal、11revision上限、12異profile、13逆引き境界、14Unicode、15日本語FTS、16短文字検索、17sparse distinct、18未生成表示、19同一request再送、20 cross-DB予約競合、21 CAS、22 staging crash、23 validated crash、24 head切替crash、25応答消失、26 outbox重複、27外部編集、28 Windows file lock、29容量不足、30 pin GC、31 WAL backup復元、32未知新版、33 migration途中停止、34 index破損とwork保持、35増分全量同値、36性能。全件未実行。故障注入と独立oracleを要求。

## 12. 残作業
正式DDL候補の作成、SQLite実行・query plan、共通予約と正本境界の選定、Windows耐久性スパイク、全schema照合、独立レビュー。既存3 SQLは変更していない。次回v0.93 GUI統合候補。MVPに後続履歴/監査機能を強制しない。
