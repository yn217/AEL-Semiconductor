# STR-12 SQLite派生索引候補
既存index-v1.sqlを取得確認。snapshotは単一profileを保持するためst_generationで一致を検査。既存12 tableとFTSを変更しない。候補SQLはstaging DBで既存DDLの後に適用。10 table、明示index6、trigger1。
## 制約
全派生参照はsnapshot/profile/index digest複合キー。edgeの両端はkind付きnode registry。fragment nodeは実fragment参照必須。候補rankはrun内一意、score範囲、span半開。JSON型と正本kind、hash形式、byte長/UTF8境界、symbol/process実体、payloadと列一致、候補必須fragment数はCore seal検査。SQLだけで意味正当性を保証しない。
## 公開
stagingを単一writerで構築、foreign_key_check/integrity_check、Core検査、seal、immutable DBとして公開。現行pointer CASと正本headは別。旧DB保持、失敗時現行維持、head更新後索引失敗はindex_pending。公開DBの書込禁止は接続read-onlyとファイル管理で保証する設計、DDL triggerでは未強制。電源断耐性は別試験。
## 探索
out/in indexで隣接edge取得、visitedはnode kind/id/profile/bit range/direction。hop/node/edge上限とfrontierを保持。SQL再帰だけでbit意味やCDC安全を証明しない。span検索はartifact/start/endで候補絞込、実測EXPLAIN QUERY PLANとp95を後続確認。差分は依存閉包不明なら全profile再構築。cache keyにindex digestを含める。
## 作業DB境界
search_run/candidateはseal済み結果の派生格納案。実行中job、AI exchange、impact、永続request registryは別作業DB候補で未定義。承認は既存正本のみ。既存traceへの正式意味参照追加も保留。世代削除はDBファイル単位を基本とし、個別DELETE cascadeの完全性は未検証。
## 受入候補
D01 DDL適用、02 profile不一致、03 別snapshot参照、04 別index参照、05 edge型、06 fragment実体、07 span逆転、08 rank重複、09 score範囲、10 JSON不正、11 原文超過、12 UTF8境界、13 payload不一致、14 候補空、15 FK検査、16 双方向探索、17 cycle、18 打切り、19 seal失敗、20 CAS競合、21 旧版読取、22 index_pending、23 cache無効化、24 query plan、25 大規模性能、26 電源断。未実行。
## 残件
SQLite実行検証未済。STR-10/11の限定初稿に対応する部分DDLであり、symbol/access/process詳細、AI/impact/job作業DB、正式移行、全型制約、性能試験は未完。既存正式DDL非変更。
