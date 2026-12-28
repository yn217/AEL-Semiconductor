# SEC-AUDIT-05 SEC-019〜020 既存実装照合結果

## 追加実装の参照

SEC-019 は c50bfad9 の原文版変更による参照失効、SEC-020 は eb980794 の条件検証上限に関連する。仕様全体の受入確認は未実施。

対象: イシュー #638(親 #597)。静的な部分調査のみ。全行監査、テスト実行、正式仕様(docs/)との全面照合は未実行。
対象ファイルはいずれもリポジトリ直下にある。

## 総括
- SEC-019(章間・文書間参照解決): 該当する実装は見つからなかった。評価は未実装(PARTIAL/REUSABLE の再利用部品は下記)。
- SEC-020(意味グラフ): 変更影響グラフと依存indexは再利用できる。typed node/edge、hyperedge、探索pattern registryは未実装。

## SEC-019 章間・文書間参照解決
| 項目 | 結果 | 根拠 |
|---|---|---|
| 内部参照の存在検査 | 再利用可。ID参照の存在・kind・fieldを確認し、不正は REF-001 を報告する。 | model_loader.py:985-990 `Model.ref` |
| 明示参照(章/表/図番号、文書ID)のparser | 見つからず(未実装)。 | Grep で SEC-019/020 に言及するファイルなし。参照parserらしい定義も未確認 |
| RESOLVED/AMBIGUOUS/MISSING/EXTERNAL/UNPROCESSED の区別 | 未実装。`ref` は成功か REF-001 の二値で、AMBIGUOUS/EXTERNAL/UNPROCESSED の状態を持たない。 | model_loader.py:985-990 |
| 5軸(解決・取得・意味・適用・承認)の独立管理 | 未実装。 | 同上 |
| 循環(SCC)・訪問済み停止 | 参照解決としては未実装。BFSの訪問済み集合による停止は `scope` と `impact` にある。SCC保持はない。 | combination_impact.py:97-128, 131-175 |
| 探索上限で止まったfrontierの永続化 | `impact` は `complete=False` と frontier を返す。`scope` は missing を返すだけで、再開用frontierは持たない。どちらも永続化の証拠は未確認。 | combination_impact.py:163-166, 124-125 |
| 期待集合Eと検証済みVの差 E−V | 未実装。 | 該当定義なし |
| RAG検索hitゼロを不存在証明にしない | 未確認(RAG実装自体を調べていない)。 | 未実行 |

## SEC-020 意味グラフ
| 項目 | 結果 | 根拠 |
|---|---|---|
| 旧新snapshot比較・削除edge追跡 | 実装あり。before と after のedge和集合を逆向きに辿り、added/removed/meaning_changed などの原因種別を付ける。 | combination_impact.py:131-175 |
| 最短説明経路の保持 | 実装あり。cause ごとにBFSの親を保持し、表示要求時に経路を復元する。 | combination_impact.py:157-175, 178- |
| Artifact→Anchor→Requirement→Trace 等のedge生成 | 実装あり。source_anchor、source_context、requirement_source、child_requirement、trace_anchor、outgoing_trace、trace_owner、trace_target を生成する。VerificationPattern の分岐は未精読。 | change_impact.py:79-105 |
| 間接到達Artifactでの探索停止 | 方針はイシュー記載どおり。コードでの停止位置は未精読。SEC横断探索へそのまま流用すると網羅性を欠く。 | change_impact.py(未精読) |
| DependencyIndex の正逆index、scope上限 | 実装あり。providers/consumers の正逆index、既定100000 node/500000 edge。上限超過は `status='unknown'`、`complete=False`、missing を返す(打切りをUNKNOWNで表現)。 | combination_impact.py:87-128 |
| meaning/scope digest の分離 | meaning_digest と scope digest は確認。evaluation/approval/execution digest の分離は未確認。 | combination_impact.py:41-79, 128 |
| 意味Hash一致は論理等価証明ではない | 未確認。注意書きはコード上で未確認で、契約側の確認が必要。 | 未確認 |
| 定数bit/part select、限定concat、overlap | 実装あり。`+:`/`-:` 対応、concat は深さ8・64 parts、動的index・一般式は None を返す(未知として扱う設計)。overlap は same_signal/width_unknown/overlap を返す。 | hierarchy.py:12-28, 34-70, 73-78 |
| 同名信号のinstance/domain別node化 | 未実装または未確認。hierarchy は module 内ローカル名のみを扱う。 | hierarchy.py:12-17 |
| module_index_cache(参考) | weighted LRU、既定32 entries/200000 nodes、同一keyの並行build共有(`get_or_build`)。eviction時に探索証跡を保持するかは、同cacheがモジュール索引用で証跡を持たないため対象外。 | module_index_cache.py:8-16, 61 |
| typed node(Source/Condition/Effect/Signal/State/Event/Resource ほか)、typed edge(READS/WRITES/GUARDS/TRIGGERS ほか) | 未実装。既存のedge reason は変更影響用の少数のみ。 | change_impact.py:79-105 |
| hyperedge/関係node、共有資源×同時イベント×優先順位の探索義務、20探索pattern registry | 未実装。 | 該当定義なし |
| 22 node/25 edge/20 pattern の正式契約との照合 | 未実行。リポジトリ内の Grep で SEC-019/SEC-020 を含むファイルが見つからず、docs/ の該当章を特定できなかった。 | Grep 結果 |
| 100000 node/500000 edge 負荷、既存API回帰、cache消失 | 未実行(テスト未実行)。 | - |

## 矛盾・注意
- イシュー本文の行数(hierarchy.py 184行 など)は未照合。hierarchy.py の最後の定義は81行目 `children` で、本文の行数との対応は未確認。
- 正本(docs/)は変更していない。

## 未実行
全行監査、テスト実行、docs/ との全面照合、子Issue作成、重複確認、実装。
