# ケース同一性・Gap承認遷移 詳細契約 v0.28（レビュー候補）
## Python Core の正規化候補

動作組合せの正規化では occurrence・step・operation・resource の ID 索引を呼出し内で再利用する。重複 ID は未解決として扱う。期待値ごとの step 全件走査を避ける。合成 2,000 step・2,002 expectation の比較では旧走査約 1,488/1,539 ms、索引経路約 109/108 ms で、正規化結果は一致した。単体計測であり、実プロジェクト全体の速度は別途測定が必要。

カタログ照合では各ケースが参照する operation と resource のみを取得する。無関係な定義をケースごとに走査しない。未解決・無効な定義は従来どおりキー生成を許可しない。

`combination_identity.py` は決定表と限定された2 occurrenceの動作組合せの正規化・ハッシュを実装する。
参照・観測点・カタログの検証を先に実施する必要がある。未解決または対象外の動作組合せはキーを返さない。
既存の手動プレビューに構造化カタログがない場合、キーを推測しない。
決定表のプレビューは共通ハッシュ処理を利用する。
固定ベクタは `python -m unittest discover -s tests -p test_combination_identity.py` で照合する。
正本への統合と独立レビューは引き続き未完了。

## 1. DecisionCase
identity=[tableId,profileId,[[axisId,partitionId],...]]。軸はASCII ID昇順、全軸を1つずつ選択。compact UTF-8 JSON、空白なし。SHA-256大文字hexにDC-を付加。snapshot、revision、期待値、画面順は含めない。partitionの意味変更は新IDまたは置換記録を要し、既存partition IDを別意味に再利用しない。
## 2. InteractionCaseの限定正規化
M2で自動同一候補を算出するのは2 occurrence、relation1件（same_edgeまたはbefore）、単一domain、resourceBindingが全て解決済みの場合のみ。未解決、追加interval、3件以上はsemanticKey=nullで手動重複レビュー。正本IDは変更しない。
正規化配列の順番:
[version,profileId,componentRef,instancePath,domainRef,occurrences,relation,initialConditions,steps,observationPoints]
version="ICKEY-1"。
occurrences各要素=[operationId,phaseId,edge,transactionOrdinal,sortedResources]。transactionOrdinalは候補順で初出0,1。sortedResourcesは[resourceRef,[[axisId,value],...]]の昇順集合（case labelは含めない）。resource relationは実座標と矛盾しないか事前検査、unknownで未解決ならキーなし。same_edgeは両occurrence順を候補化し、beforeはfrom→toのみ。relation=[kind,minOffset,maxOffset]。条件は[location,domainRef,predicateText]の順序非依存集合。stepsはedge昇順、各step=[edge,domainRef,sortedStimuli]、刺激=[location,phase,value]。observationPointsは[edge,location,phase]の集合。location=[componentRef,instancePath,symbol]、valueは[tag,value]。predicateTextは原文文字列のまま。式の意味同値を推測しない。
各配列要素の整列はcompact JSONのUTF-8 byte列辞書順。JSON stringは非ASCIIをそのままUTF-8、制御文字を標準JSON escape、未対応surrogate拒否。数値は非負の安全な整数、任意精度値は文字列。最小候補byte列をSHA-256でハッシュしICKEY-1:小文字hex。期待値、根拠、局所ID、表示名、snapshotは除く。期待値の変更はevaluationDigestと承認を更新しcase record IDを維持する。評価digestの完全な依存ベクタは未決。キー一致でも削除・統合は人レビューのみ。
## 3. Gap状態遷移表
全遷移は有効なReviewを持つGapActionのみ。actionのgapRevision/gapDigest/profileと前任head一致を確認。表外は422、競合は409。未承認actionはpendingのみ。
|現在 review/disposition|action|次 review/disposition|追加条件|
|---|---|---|---|
|candidate/open または candidate/needs_input|confirm|confirmed/open|対象期待と検索範囲明示、未取得資料ありなら限定scope|
|candidate/open または candidate/needs_input|reject|rejected/open|反証参照|
|candidate/open または confirmed/open|request_input|同review/needs_input|不足資料明示|
|confirmed/open または confirmed/needs_input|draft_ready|confirmed/draft_ready|関連draft参照|
|confirmed/open または confirmed/draft_ready|awaiting_change|confirmed/awaiting_change|変更対象参照|
|confirmed/open,needs_input,draft_ready,awaiting_change|recheck|confirmed/recheck|現行snapshotと評価digest|
|confirmed/recheck|resolve|confirmed/resolved|現行再評価で診断解消|
|confirmed/open,needs_input,draft_ready,awaiting_change,recheck|accept_risk|confirmed/accepted_risk|残リスク・理由・明示承認|
|confirmed/resolved または confirmed/accepted_risk|reopen|confirmed/open|理由|
|rejected/open|reopen|candidate/open|理由|
staleは入力意味変更により派生。旧chainを履歴に残し、現行gap revisionについて再評価してcandidate/openから新chainを開始する案。旧headを消さず版別に保持。snapshotだけの変更で意味digestが一致する場合、既存19のレビュー有効性を検査する。resolveはRTL/検証PASSを意味しない。分岐・循環は状態確定禁止。Review APIの追加kind承認、再評価digest、ファイルjournalは正式統合で検査。
## 4. 検査
[同一性・遷移の試験契約](../../tests/contracts/combination-identity-review-cases.json)。正規化の限定範囲と期待結果を記述。参照実装・独立hash検証・実Core試験は未完了。正式候補への追加規則であり旧schema v1には影響しない。

## v0.29 参照実装と固定vector
[参照実装](../../tests/contracts/reference/combination_identity.mjs)、[固定vector](../../tests/contracts/combination-identity-vectors.json)、[Node検査runner](../../tests/contracts/check_combination_identity.mjs)を追加。Unicode scalar順は有効UTF-8のbyte順と一致するため、未対応surrogateを拒否した上で比較する。参照実装の前提はCoreの形式・参照・観測・承認検査完了であり、単独で製品の意味検査を代替しない。resource domain未確定は限定正規化の対象外。固定2 hashはPython hashlibで別計算。11 canonical vectorの期待はJS実行で照合済み。Node runner全体の実行は未済。評価digest、完全な参照解決、独立人レビューは残る。

## v0.30 評価Digest・変更影響
[詳細契約](combination-digest-impact-contract.md) を追加。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。

## Gap遷移の候補実装

`gap_review.py` は状態遷移表を評価する副作用のない候補実装。対象版・profile・前任headを照合し、未承認の操作は状態を変更しない。再評価は現行snapshot・gap digestに結び付いた結果を必要とし、診断が残る場合は解決を拒否する。未取得資料がある確認では限定範囲の承認を検証器に要求する。

`gap_journal.py` はローカル候補ジャーナル。SQLiteの書込トランザクション内で前任headを照合し、操作記録と状態を同時に保存する。同一操作の再送は冪等、同一IDの内容変更は拒否する。未承認操作はpendingとして記録し、承認時に再検証する。承認権限と再評価結果の検証は呼出側の責務であり、API・画面からの正式な承認経路は未統合。

`python -B -m unittest discover -s tests -p test_gap_journal.py` で再起動、同時更新、ロールバック、再送を検査する。

`python -B -m unittest discover -s tests -p test_gap_review.py` で遷移を検査する。入力のschema検証、Reviewの権限・digest検証、反証と提案の内容検査、永続化時のCAS、API・画面統合は呼出側の未実装事項。既存の正本やReviewの承認対象は変更していない。
