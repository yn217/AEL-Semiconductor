# 条件分割・高次組合せ探索詳細 v0.32（候補）
## 1. 適用範囲
35/91/v0.31を補足。M2は承認済み有限軸の列挙、M3は型付き式からの分割候補・solver・有界探索、M4はAIによる抽出候補。仕様未定義をRTLで補わない。既存schemaは変更しない。
## 2. 整数軸の分割
入力は閉区間[L,U]、型、承認済み比較定数、境界観点、根拠。任意精度整数を使用。L>Uはエラー。切断点集合をL,U+1で初期化。比較 x<c または x>=c はc、x<=c または x>c はc+1、x==c または x!=c はc,c+1を追加。境界点bを単独検査する場合b,b+1を追加。L..U+1内に限定し重複排除、昇順隣接点a,bから[a,b-1]を生成。端点観点はL,L+1,U-1,Uのうち範囲内を単独化。代表値は各区間の下端・上端（重複排除）。代表値で区間全体を証明したとは扱わない。
複数変数比較、算術、bitmask、signed cast、overflowはこの分割だけで均一性を主張しない。91の型付き解析へ送る。X/Zは別型・別scope、2値へ強制変換しない。非法入力は物理的入力可能領域に含め、拒否期待を別途評価する。
## 3. 分割の検証
PartitionSet候補={axisRef,domainPredicate,partitions,sourceAnchorRefs,profileId,ruleVersion,scopeDigest}。各partitionにpredicate、代表値、境界値、根拠、review参照。整数区間は隣接性・空集合・重複・端点を決定論的に検査。一般式は91のD∧Aの充足確認後、各pairのoverlapと全体gapを検査。空領域、仮定矛盾、timeoutは完了不可。新しい切断点は旧partitionを置換し旧IDを別意味に流用しない。
## 4. 組合せ骨格
カタログを安定ID順に固定。n種類の同時k動作は非減少index列、重複を許す。n>0なら件数C(n+k-1,k)。方向付きk動作は順序付き列n^k（全順序骨格のみ）。n=0,k>=1は0件。k=0は対象外。任意精度件数。混合基数でphase、条件、時間、資源、transaction関係を展開。同一operationの複数occurrenceは別局所ID。骨格の順序正規化は実ケース同値の証明ではない。v0.29の限定semanticKey以外は手動重複レビュー。
transactionの同一性はrestricted growth stringで列挙: a0=0、ai∈[0,1+max(a0..a(i-1))]。k=3なら000,001,010,011,012。資源座標は登録済み有限値から列挙し同一性を導出。別labelを異資源とみなさない。時間は単一domainのedgeを初期対象、同時は同edge、beforeは正の差。異domainはM2自動展開対象外、M3でも時間モデル未定義ならunknown。
## 5. 高次探索と枝刈り
優先順位は (明示仕様要求, reset/error介入, 共有資源への競合更新, 優先規則, その他) の順、同順位は安定キー順。優先度は実行順のみ。pairwiseで三つ組を代替しない。全順序/同時以外の部分順序・overlapは別骨格族として手動登録またはM3候補。maxArity/maxEdges/maxInFlightの外側はout_of_scopeとして明示し分母不明ならnull。
枝の状態: pending,expanded,structural_invalid,proven_unsat,unknown,deferred。構造不正（未定義phase等）は診断、入力欠落はunknown。承認済み仮定のもとでprefix UNSATなら子孫も同一仮定・単調な制約追加の場合のみ探索省略候補。証明範囲、query digest、solver版、子孫数（不明ならnull）を保持。枝刈りは到達性/適用除外の自動承認ではない。禁止刺激の拒否検証を消さない。RTL由来UNSATは仕様義務除外に使わない。timeout/unknownは保留。優先順位・予算による省略はdeferred。
## 6. 永続化
ExplorationFrontier候補={planId,revision,family,prefix,nextChildOrdinal,inputDigest,state,reason,proofRef}。prefixと子cursor、生成target、集計を同一transactionでcommit。再開時plan revision/digest照合。prefix範囲の重複登録禁止。骨格件数、展開済み件数、枝刈り証明付き範囲、未展開、unknown、承認除外を別集計。予算終了はpartial。全域件数が未知なら進捗率null。列挙完了と評価・承認完了を分離。
## 7. FIFO具体例（既存default仕様）
根拠 examples/sync_fifo/specs/fifo.md REQ-FIFO-002/003/004/005/006/007/008。DEPTH=8のoccupancyを0,1,2..6,7,8に分割。rst_n,wr_en,rd_en各2値で40区間ケース、全整数値を展開すると72ケース。既存24行oracle（0,4,8代表）は置換しない。reset=0では受付0、post occupancy/pointer/rd_valid/rd_data=0、memory物理clearは要求しない。reset=1ではpre full/emptyから受付、同時fullはreadのみ、emptyはwriteのみ。pointer wrap、memory書込禁止、データ順序、rd_data保持は別観測義務。occupancyだけではデータ順序を証明しない。DEPTH=1は分割器の合成試験でありdefault製品保証ではない。
## 8. 他IPへの展開候補（実fixture照合前）
AXI: AW/W/Bの独立handshake、同一/異ID、stall、burst最後、複数outstanding。L2 MSHR: hit/merge/allocation/free、同一line/異line、同一entry/異entry、refill競合。NoC: send/credit return、同一/異VC、credit 0/1/MAX、reset介入。これらは観点候補であり各IPの実際の優先順位・合法性・期待値を断定しない。原文確認後に義務化する。
## 9. 検査
固定区間・骨格・transaction分割ベクタと意味試験契約を追加。参照計算は製品Core、solver、DB永続化の受入ではない。正式schema/API/DDL統合、実IP oracle、独立レビューは残る。

## Workbench の整数分割候補

検証計画のセルから、要求アンカーを根拠に整数の閉区間、定数比較、単独境界値を入力できる。Python 側で任意精度整数を使用し、API は十進文字列を返す。宣言された範囲の隣接性と比較の区分を検査する。原文の範囲自体の正しさは別途レビューが必要。候補はローカルに保存でき、同一 snapshot・入力の保存は冪等。保存済み一覧は最新100件。一般式、四値、複数変数、承認済み分割への昇格は未実装。

分割候補は別の自己申告確認者が承認・却下できる。判定は候補 digest と snapshot に固定し、履歴を保持する。承認は分割案の確認に限り、検証実行や要求承認には反映しない。承認後の探索への自動接続は未実装。

承認済み分割は Workbench で軸を明示選択し、区間の直積を50件ずつ展開できる。API は同一 snapshot・要求・受入条件・観点の承認済み候補だけを受け付ける。同一軸の重複選択を拒否し、総数と位置は十進文字列で返す。展開は区間と代表値の一覧であり、期待値・実行・網羅性の承認は未評価。

列挙台帳は選択した承認済み軸の scope digest に固定する。Workbench から累積予算を指定して50件ずつ登録できる。対象登録と cursor 更新は同一 SQLite transaction で行い、競合 cursor を拒否する。予算到達時は部分停止し、予算を増やして再開できる。登録済み対象はページ表示できる。登録状態は queued で、評価・レビュー・検証合格の完了を意味しない。

登録対象には仕様根拠付き期待動作候補、要仕様確認、独立レビューを記録できる。版競合と自己承認を拒否し、変更履歴を保持する。評価完了は全対象に候補または承認がある状態、レビュー完了は全対象が承認された状態とする。実行結果や PASS は生成しない。
