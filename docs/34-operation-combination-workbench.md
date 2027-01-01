# 34 動作組合せ・時系列検証 Workbench v0.9

## 実装中の手動比較ビュー

同期 FIFO の `analysis/interaction-preview.json` に、§6 の9候補を収録した。Workbench の「動作組合せ」から時間関係、行と列の範囲、候補、edge ごとの刺激・期待を閲覧できる。同 edge は対称表示し、前後関係は方向を保持する。期待の原文と共有根拠を持つ要求の関連候補へ移動できる。

`interaction_preview.py` は候補の構造を検査し、snapshot と候補ファイルの digest を応答に含める。行列と時系列は分割取得する。単一 clock domain の手動候補を対象とし、承認・実行・動作意味の証明は行わない。正式な正本統合、レビュー保存、実測波形、複数 domain の解析は未完了。

時系列の「動作・時間関係の候補を編集」からステップ・動作・時間関係・資源・期待値を編集し、理由付きのローカル候補版を保存できる。JSON直接編集も利用できる。「保存候補を表示」で行列と時系列を再評価する。保存時に時間関係・参照・版競合を検査する。元ファイル変更後は明示的な再確認が必要。仕様不足レビューは元プレビューを対象とし、保存候補の承認は行わない。フォームの限定回帰検査は `node tests/interaction_editor.mjs`。

`during` と `interrupted_by` は第2動作の開始が第1区間内にあることを検査する。`overlap` は両区間の交差を検査する。境界 edge の一致は構造上許容し、その動作が実際に成立するかはレビュー対象とする。
時系列の「時間関係・資源関係」から occurrence の phase、edge、登録済みの transaction/resource ラベルを確認できる。別ページの端点への移動も可能。
表示範囲の診断候補は、期待値未記載、根拠未記載・未解決、同一観測点の整数リテラル競合を区別する。自由記述の意味や仕様全体の欠落は自動判定しない。

同一domainの連続edgeで、同じ観測対象の明示的な整数postと次のpreが異なる場合は連続性の確認候補を表示する。入力変化や非同期動作の可能性があるため、動作失敗とは判定しない。別ページの期待値と根拠も確認できる。

対象試験は `python -B -m unittest discover -s tests -p test_interaction_preview.py`。内蔵ブラウザの操作確認は `tests/inapp_workbench_server.py` のプローブを使用する。

## 1. 目的と適用範囲
33の真理値表/決定表は、あるサンプル時点の信号値・状態・期待出力を比較する。本機能はそれに加えて、複数の**機能動作（Operation）**が同時発生、時間差、順序違い、実行中の重なり、停止/再開、異常割込みによってどう振る舞うかを列挙し、仕様漏れを発見する。単なる信号の0/1組合せ、FSM状態網羅、テストケース一覧だけで完成としない。

Operationはwrite/read、allocation/free、merge/refill、AW受付/W転送/B応答、credit消費/返却、reset、clock停止/再開等、設計仕様に基づく意味のある動作を表す。信号値はその開始・成立・完了を識別する根拠であり、VALID提示とhandshake受理を別イベントとして扱う。
小規模の手動登録、操作ペアの一覧、同時/前後/重複の選択、サイクル表、欠落表示と原文比較をM2追加要求（DEV-019/020）とする。M0の左右比較を先に成立させる。自動状態探索、SMT/formal連携、非同期クロックの詳細探索はM3以降、AI生成はM4。既存スキーマv1へ無断でフィールドを追加しない。

## 2. 分析対象の分解
|次元|例|
|---|---|
|動作の種類|Write, Read, Reset, Allocate, Merge, Refill, Free|
|発生段階|request/present, accept, start, in_progress, complete, abort|
|資源関係|同一entry、異entry、同一bank、同一line、別line、同一VC、別VC|
|時間関係|同edge、A→B、B→A、A実行中B、B実行中A、同時完了|
|条件|初期状態、空き資源、backpressure、優先順位、profile|
|繰返し|単発、連続、間欠、再試行、wrap、長期停止|
|介入|reset、clock停止、error、flush、abort、timeout（仕様上の適用性を確認）|
|結果|受付/拒否、状態更新、data、順序、保持、完了通知、回復|

Operation IDは安定。動作名が同じでもinstance/domain/profileが異なる場合は別の適用対象。同じ動作を複数transactionで重ねる A×A も対象。たとえば同一lineへの連続missや2 requesterからの同時AW。動作の発生条件をRTLから推測しただけでは仕様上の根拠にしない。

## 3. 動作ペアマトリクス
画面の左上に機能階層/Operation一覧、中央に行=A、列=Bのマトリクス。セルは単一のPASS色ではなく、選択した関係種別について仕様根拠、検証義務、未判定、競合を件数表示。対角セルも省略しない。方向付き関係では A→B と B→A を別セル/別条件として扱う。同edgeの対称セルは同一ケースへの参照にして二重計上しない。関係タブ:
- 同時成立（同一domain・同edge）
- 前後関係（A→B / B→A、遅延範囲）
- 動作中の重複（Aの開始から完了までにBの特定段階）
- 中断・回復（reset/abort/error/停止再開）
- 複数transaction/資源競合（同一/異なる資源）
- 3動作以上（選択した組合せの一覧・絞込み）
セル選択で下段に条件・期待動作の明細表。右側は仕様書原文、RTL、検証パタン、SVA/Checkerの切替。色のみで状態を表現しない。発光なしの紺色ヘッダ、白い作業領域、細い罫線を継承。通常の左右比較に一操作で移動し、元のマトリクス選択へ戻れる。

CSV/JSON は保存先選択 API が使える場合、選択した不足フィルタと候補版を固定し、ページ単位で書き込む。中止や版不一致、取得失敗時は書き込みを破棄する。API が使えない環境では最大 2,000 件の部分出力とし、打ち切りを明示する。

## 4. 動作シナリオ一覧
|列|内容|
|---|---|
|Case ID|operation ID/phase/資源/条件/関係/構成を含む安定ID|
|初期条件|pre状態、occupancy、entry/owner/credit、in-flight transaction|
|動作A/B/C|operation、対象instance、transaction ID、発生phase|
|時間関係|同edge、前後、overlap、遅延区間、domain|
|追加条件|READY、優先度、resource relation、reset等|
|期待結果|受理、順序、状態/資源更新、応答、保持、禁止動作|
|仕様根拠|各期待への要求IDと原文span|
|検証計画|obligation/pattern/checkpoint対応|
|実装/証跡|RTL/SVA/Checkerアンカー、run/profile、評価状態|
行の期待結果は複数checkpointへ分解。ある動作が受理される条件が定義済みでも、同時動作の副作用や完了通知が未定義なら個別に警告。表に書かれていなくても原文の一般規則から確実に導出可能なら根拠を提示する。抽出不能と仕様未定義を区別。

## 5. サイクルシーケンス表示

候補プレビューはedgeを横軸、信号と動作を縦軸に表示する。入力刺激、pre、sample、postを分離し、未記録を保持や0として補完しない。信号は検索とページ切替で確認できる。

二値の候補波形は記録された離散値だけを描画する。期待値のサンプルから根拠を開ける。複数の値が同じ信号・時点にある場合は波形化せず、表で確認する。
マトリクス/シナリオ行を選ぶと横軸cycle、縦軸operation/信号/状態/transactionの表を表示。各edgeで pre / sampled / post_update を区別。動作の開始・受理・実行中・完了・中断を矩形バーまたは明示ラベルで表し、VALIDのみを受理扱いしない。
各セルを選択して仕様原文の該当条件、実装候補、期待結果、対応する検証コードへ移動。別タブで既存タイミングチャートエディタの連携を計画（17）。入力刺激と仕様上の期待値は分離。測定波形が存在する場合のみ実測レーンを表示し、期待波形/説明図/シミュレーション結果を混同しない。
- 同時条件: 1edgeの複数動作は同じpre状態で判定し、仕様の優先/merge規約でpostを決める。
- 順序: Aのrequest→BのacceptとAのcomplete→Bのstartは別。
- 非同期: domain間に共通cycle番号を仮定しない。局所edgeと因果/時間窓を記述。未同期の順序はunknown。
- 長時間: 繰返し、範囲、event-based縮約を使用し、展開していないcycleは省略範囲を表示。
シーケンス上の期待が未定義なら空白を0/保持へ変換しない。

## 6. 評価例: 同期FIFO（現行仕様からの導出候補）
現行のREQ-FIFO-001〜008に基づく。reset解除中、非fall-through、DEPTH=8。以下は既存仕様の追加解釈ではなく確認用シナリオ。正式なリンク承認と実行は別。
|ID|初期条件|動作の組合せ|期待|根拠|
|---|---|---|---|---|
|OPC-FIFO-01|Full|Write要求＋Read要求、同edge|write拒否/read受理、occupancy 8→7、write pointer保持|003/004/007|
|OPC-FIFO-02|Full|Read受理→次edge Write要求|8→7→8、次edge write受理|003/004/007|
|OPC-FIFO-03|Empty|Write要求＋Read要求、同edge|writeのみ、read拒否、0→1|002/004/007|
|OPC-FIFO-04|Empty|Write受理→次edge Read要求|0→1→0、書いたデータの登録応答|001/002/007/008|
|OPC-FIFO-05|中間|Read＋Write、同edge|両受理、旧先頭の応答、occupancy不変|001/004/007/008|
|OPC-FIFO-06|Full|拒否Write連続→Read→再Write|拒否中pointer/data保持、空き発生の次edgeから受理|003/004/007|
|OPC-FIFO-07|中間|Read受理→次edge Reset|登録応答後にreset、post valid/data/pointers/occupancy=0|005/008|
|OPC-FIFO-08|中間|Write要求＋Read要求＋Reset、同edge|両受付0、論理キュー廃棄|005|
|OPC-FIFO-09|wp=DEPTH-1、非Full|Write受理→次edge Write（空きあり）|wp 7→0→1、順序維持|001/006/007|
OPC-FIFO-02 の具体例:
|edge|E0|E1|
|---|---|---|
|pre occupancy|8|7|
|wr_en|1|1|
|rd_en|1|0|
|sample wr_accept|0|1|
|sample rd_accept|1|0|
|post occupancy|7|8|
|post rd_valid|1|0|
E0ではFullのためwriteを受理しない。E1では空きがあるため受理する。両edgeの書込要求データは既知で安定、reset解除。E0の受理readは旧先頭を返す。ケースは既存のVP-FIFO-003-03等との重複候補をレビューし、同じ期待を別の義務として無意味に二重計上しない。

## 7. 評価例: 複雑IP
以下の期待は各examplesの現行ドラフトに限定。実製品やプロトコル一般に強制しない。
|IP|A|B|関係/条件|期待/確認する仕様|
|---|---|---|---|---|
|L2 MSHR|Merge request|Refill受理|同entry、同edge、waiter空き|新waiterもRESPOND対象（REQ-MSHR-006）|
|L2 MSHR|最後Response受理|新規Allocation|同edge、pre FREEなし|同edge再利用不可（006）|
|L2 MSHR|最後Response受理|同一line request|同edge / 次edgeを比較|同edge stall、次edgeはpre条件で再判定（002/003/006）|
|L2 MSHR|Memory command stall|別entry request|overlap|送信選択/payload保持（004）、他requestは自身の受付条件に従う（002/003）|
|AXI Write Arbiter|WLAST提示|WREADY低下|同edge / 複数edge|owner/状態/counter保持（REQ-AWA-003/004）|
|AXI Write Arbiter|最終W受理|他AW要求|同edge、B未受理|RESPへ、AW受付不可（004/005）|
|AXI Write Arbiter|B応答stall|次AW要求|overlap|owner保持、次AW拒否（005）|
|NoC|Send要求|Credit return|pre credit=0、同edge|そのedge送信不可、次edge利用可能（REQ-NOC-002）|
|NoC|Tail提示|out_ready=0|overlap|owner保持、pop/credit消費なし（004/005/006）|
|NoC|Send VC0受理|Return VC1|同edge|credit別々更新（002）|
|NoC|Owner待ち|別packet要求|overlap|interleaveなし（004/007）|
未知のエラー回復や片側resetは未定義/対象外の既存記述を維持し、テスト期待として捏造しない。

## 8. 組合せ探索と停止条件
1. 仕様からOperationとphase、共有資源、状態、前提、完了条件を候補抽出。設計者が承認するまで候補。
2. 動作ペアを対角含め列挙し、同時/前後/重複/介入を展開。時間関係の有効性と同一/異資源を分類。初期状態と遅延範囲を明示。
3. 仕様上の合法/禁止/対象外/未決を分離。到達不能の主張には根拠が必要。禁止動作は発生不能と同義ではなく、拒否/エラーの期待を必要とする場合がある。
4. 各ケースの受理/副作用/出力/順序/保持/完了の期待を独立に照合。重複規則、優先順位不明、未定義結果を発見。
5. 既存の義務とパタンに関連付け、未対応はdraft提案。追加3動作以上は共有資源・同時更新・reset等のリスクと仕様の要求を基に展開。pairwiseだけで終了しない。
6. 有界探索では最大edge数、最大in-flight数、構成、時間窓、探索済み/未探索を記録。上限到達は「未探索」であり「漏れなし」ではない。非有界の進行性は別formal/解析対象。
分母は選択された条件空間・関係種別・時系列上限と版で固定。候補列挙完了、適用判断完了、仕様定義完了、計画充足、実装リンク、実行、PASSを独立表示。未知の動作や未知の要求がゼロとは保証しない。

## 9. 追加診断
|ID|内容|
|---|---|
|OPC-01|動作の同時成立時の優先・排他・merge規約が不明|
|OPC-02|A→BとB→Aの順序依存に対する期待が不明|
|OPC-03|実行中のB発生（overlap）に対する受付/保持/回復が不明|
|OPC-04|完了/解放/再割当の境界edgeが不明|
|OPC-05|同一/異資源の条件が不足|
|OPC-06|複数transactionの順序、重複、欠落に対する期待が不明|
|OPC-07|reset/error/abort等の介入時の副作用が不明|
|OPC-08|停止/再開、連続/間欠、再試行の条件不足|
|OPC-09|根拠ありだが検証義務/パタン/checkpoint未割当|
|OPC-10|環境仮定、到達性、探索範囲が未確認|
各診断にcase/phase/output単位の根拠、snapshot、profile、確認済み/候補を付ける。ユーザーが「未定義を確認」と承認した時だけ確定の仕様漏れとする。矛盾/FAILも別軸。

## 10. データ/API拡張契約案
OperationDefinition {id, componentRef, scope, profileRefs, phases[], resourceRefs[], guards[], sourceAnchors[], reviewState}
OperationPhase {id, trigger, clockDomainRef, samplingPhase, condition, sourceAnchors}
InteractionCase {id, tableId, operationOccurrences[], temporalRelations[], resourceRelations[], initialConditions[], inputSteps[], expectations[], applicability, reachability, bounds, snapshotId, profileId}
Occurrence {id, operationId, phaseId, transactionRef, resourceRef}
TemporalRelation {fromOccurrenceId,toOccurrenceId,kind, minOffset?,maxOffset?,domainRef?, timeUnit?, basis}
Expectation {id, eventRef, observable, predicateOrText, timing, sourceAnchors[], obligationRefs[], status}
relation kind = same_edge / before / during / after / overlap / interrupted_by。beforeの遅延0をsame_edgeと混同しない。型付き式未対応の段階はTextを人がレビューし自動真偽判定しない。
既存Requirement/VerificationObligation/VerificationPattern/Trace/EvidenceRunを再利用する。Operation/InteractionCaseの正式schema/OpenAPI追加はDEV-019で契約レビュー。試作fixtureは製品正本(.sael)と分離。APIはsnapshot/profile固定、case一覧/詳細、マトリクス集計、根拠取得、draft提案を提供し、承認状態をUIから偽造しない。

## 11. 受入基準
OPC-AT-01: 真理値表だけでなく同時/前後/重複/中断のタブ、動作ペアマトリクスとシナリオ表がある。
OPC-AT-02: 同時Full read/writeとread→次edge writeを区別し、8→7→8のシーケンスを原文に照合。
OPC-AT-03: L2 MSHRのmerge/refill同時とfree/alloc同時を別条件にする（M5 fixture連携）。
OPC-AT-04: AXI/NoCのVALID提示と受理、tail/LAST stallを区別（M3/M5）。
OPC-AT-05: 同一動作の異transaction、同一/異資源、順序逆転を見える化。
OPC-AT-06: 隔離fixtureの未定義期待/優先順位競合を発見し、正本は変えない。
OPC-AT-07: 期待の各セルから仕様/RTL/検証パタン/SVAへジャンプし、候補と承認を区別。
OPC-AT-08: 3動作以上のケースと未展開範囲、探索上限を明示。
OPC-AT-09: 異domainのedgeを無根拠に同時扱いしない（M3）。
OPC-AT-10: 未実施/旧版/FAIL、仕様欠落、計画不足を混同しない。
OPC-AT-11: 操作ペア・シーケンスの全体/不足のみ表示、キーボード、CSV/JSON出力を実ブラウザで確認。

## 12. M2詳細実装契約（v0.18、レビュー対象）
### 12.1 型
OperationDefinition: id, componentRef, label, phases[], resourceRefs[], sourceAnchorRefs[], reviewState。Phase: id, kind=request/accept/start/in_progress/complete/abort, domainRef, samplingPhase, conditionText。Occurrence: id, operationId, phaseId, transactionLabel, resourceLabel。transactionLabelはcase内の同一性を表し、実行時IDとは別。InteractionCase: id, profileId,snapshotId, occurrences[], relations[], resourceRelations[], steps[], expectations[], applicability,reachability,stimulusLegality。occurrencesは2以上（3以上の手動登録も許可）。Relation: from,to,kind, minOffset,maxOffset,domainRef。same_edgeは同domainかつoffset=0、beforeはminOffset>=1、maxOffset>=minOffset。overlap/during/interrupted_byは開始・終了phaseを明示し、M2は手動確認。異domainの自動順序判定はM3。
Step: edge（0以上の整数）,domainRef,pre[],sample[],post[]。各値はobservableRef, expectationまたはstimulusValue。期待と刺激は別配列。Expectationは33のkindを再利用し、id,stepRef,observableRef,phase,sourceAnchorRefs,obligationRefsを追加。
### 12.2 ケース同一性
同edge対称ペアはoperation/phase/資源関係をソートし同一ケース参照。方向付きは順序を維持。同一operation対角は別occurrenceを保持。transaction/resourceのラベル名変更で意味IDが変わらないよう初出順に正規化する。M2で曖昧な高次グラフ同型は統合しない。異なる初期条件、phase、遅延、期待観測時点は別ケース。重複候補を自動削除しない。
### 12.3 マトリクスとシーケンス
行列はOperation IDの表示順。対角を表示。セルはcase件数、未定義候補、競合、未割当を別集計し、対称セルの総計は一度だけ。空セルは未登録と表示し対象外にしない。関係タブ変更は同一Operation選択を維持。選択ケースのedgeを昇順表示し、pre/sample/postを固定3列群とする。省略edgeは範囲表示。前後のpost/preが不一致なら診断し自動補正しない。M2の時系列は人が登録した期待であり実シミュレーションではない。
### 12.4 受入追加
OPC-D01 同edge A/BとB/Aは同一参照、beforeは別。OPC-D02 同一動作2transactionの対角を保持。OPC-D03 異domain same_edgeを拒否。OPC-D04 offset逆転を拒否。OPC-D05 Full同時と次edge再writeを区別。OPC-D06 3動作手動登録を表示、未探索高次範囲を明示。OPC-D07 VALID提示とacceptを区別。OPC-D08 期待未定義を0に変換しない。

### 時系列プレビューの索引

プレビューの版ごとに edge 順の step と観測・動作・時間関係・資源関係の索引を構築する。
表示時は指定された step の項目を取得し、ページ外にある関係の端点も保持する。
索引は候補ファイルの変更時に再構築し、元ファイルは変更しない。
検査には `python -m unittest discover -s tests -p test_interaction_preview.py` を使用する。

不足フィルタの診断は snapshot、profile、プレビュー版ごとに保持する。
一覧とペア選択で同じ診断を再利用し、版変更時は再計算する。
キャッシュはプロセス内の最大4版で、承認や実行証跡は生成しない。

## v0.26 追加型の統一候補
[組合せ検証機械可読データ契約](combination-record-contract.md) と candidate schema を参照。旧フィールド列挙は設計経緯として保持し、候補実装では新契約を使用する。既存正本schema v1への正式統合は未完了。


### 正規動作組合せのローカル候補

登録済みケースの編集では正規 JSON を使用する。保存時にスキーマ、動作・段階・時刻の参照、
資源と根拠を検査し、原文を保持したままローカル SQLite に版を追記する。
保存候補は比較マトリクスと時系列で再表示できる。変更ケースの実行結果は未実施として扱う。
再基準化時は他の保存候補も現行 snapshot の参照で再検査する。承認は継承しない。

追加のローカル経路は `/api/v1/interaction-record-draft` と
`/api/v1/interaction-record-preview`。前者の GET は snapshot と任意の case、
POST は snapshotId、baseDigest、revision、case、reason、rebase を受け取る。
後者は既存プレビューと同じページ指定で保存版を取得する。

### 同期FIFOの明示バインドによる候補評価

`sael --project PROJECT --format json fifo-pair-preview --input pair.json` は
ローカルJSONを読み、候補だけを返す。入力の `case` と `operations` は動作組合せの
構造を使用する。`operationKinds` は操作IDから `read_request` / `write_request` への
明示対応、`initialOccupancies` は資源ラベルごとの初期占有数、`depth` は正の整数とする。
各 occurrence は request phase と資源ラベルを持つ。異なる資源の関係は
`resourceRelations` に明示する。隣接edge間に他の要求やresetがない場合を評価する。
資源・クロック・初期状態が不明なら未確定を返す。入力や正本は変更しない。
