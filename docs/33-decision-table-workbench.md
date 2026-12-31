# 33 組合せ検証・仕様漏れ探索 Workbench（Decision Table）v0.8

## 目的
真理値表のように入力条件・内部状態・構成・同時イベントの組合せを行として展開し、期待動作が仕様書に定義されているか、RTLの実装、検証パタン、checker、実行証跡が対応しているかを個別に確認する。単なるテスト一覧ではない。既存の24の検証義務モデルを具体化する。MVPでは小規模な手動定義の組合せ表と双方向比較を優先し、SAT/SMTによる自動分割や大規模解析は後続。

## 動作組合せとの関係
本書は単一サンプルの条件表を中心とする。複数機能動作の同時成立、前後関係、実行中重複、中断、資源競合は[34](34-operation-combination-workbench.md)で別に定義する。両ビューを組合せ検証のタブとして提供し、真理値表だけで完了としない。

## 画面

現行の候補プレビューでは条件軸と区分による全組合せの絞り込み、列幅調整、Ctrl/Shiftによる複数セル選択を提供する。絞り込み後もケースIDは元の条件集合から導出する。候補プレビューの選択は仕様承認や検証実行を伴わない。
Workbenchに「組合せ検証」タブを追加。先行モックアップの紺色ナビゲーション、白い本文、低彩度のアクセントを継承。発光、グラデーション、ネオン、常時全関係線は禁止。
- 上部: IP・機能・profile・snapshot、条件軸編集、全組合せ/不足のみ、展開/グループ化。
- 主領域: スプレッドシート風の決定表。固定ID列、条件群、期待動作群、根拠/検証状態群。列幅調整、固定ヘッダ、仮想スクロール、複数セル選択、検索。
- 右側: 選択セルの根拠。仕様原文と該当RTLを上下または左右に表示、関連パタン/チェックポイントへ切替。根拠がない場合は「仕様未定義」または「対応根拠未確認」と表示。
- 下部: 条件分割の根拠、到達可能性、重複規則、未定義出力、検証未割当を表示。選択行から仕様追加提案、検証義務/パタンのdraftを作成。自動承認なし。
- 別表示: 2軸マトリクス（残りの条件をフィルタ）、FSM遷移表、前後サイクル条件表。単なる色付きマトリクスだけでなく、行と列の条件が読めること。

## データ契約案
DecisionTable: id, title, scope, snapshot, profile, inputs[], outputs[], domainConstraints[], rules[], sourceAnchors[], version。
InputAxis: id, signalOrStateRef, domain, partitions[], samplingPhase, applicability。
Partition: id, expression, label, rationale, sourceAnchor, reviewState。
OutputAxis: id, observable, samplingPhase, valueDomain。
Rule: id, conditionByAxis, expectedByOutput, sourceAnchors, precedence, applicability, reviewState。
Case: stableId（axis/partition IDの組から導出）, reachability, ruleMatches, perOutputExpectation, obligations, implementationLinks, evidenceLinks, diagnostics。
期待値は literal/expression/hold/dont_care/undefined/unknown を区別。dont_careは仕様根拠が必須、RTLのX/Zと同義にしない。holdも明示仕様。空白はundefinedまたはunknownの理由を保持。状態のpre/sample/postとclock domainを区別。定義を追加しただけで既存承認を自動継承しない。MVP schema v1の変更は別契約レビュー。

## 漏れの分類
|コード|意味|表示|
|---|---|---|
|DT-01|適用可能な条件で仕様の期待値が明示されていない、または欠落候補|赤系「仕様未定義」/「根拠未確認」|
|DT-02|複数規則が重なり期待値が矛盾、優先規則なし|赤系「競合」|
|DT-03|仕様はあるが検証義務/パタン未登録|琥珀「検証未割当」|
|DT-04|期待値はあるがRTL/Checker対応不明|琥珀「未リンク」|
|DT-05|実行していない/古い版/判定なし|灰「未実施」/「旧版」|
|DT-06|到達性・条件分割未確認|灰「未判定」|
|DT-07|承認済みの適用対象外（到達不能は別属性、除外には根拠と承認）|灰斜線「対象外」|
|DT-08|現行の正式検証で期待と実測が不一致|赤「FAIL」|
同一行で複数の不足を保持。仕様あり/検証計画あり/実装リンクあり/実行PASSは別軸。AIが原文から抽出できなかっただけでは仕様が存在しないとは断定しない。

## 組合せ生成
入力軸の直積を生成し、仕様上の制約で除外候補を分類。排他性/全域性/到達性を確認できない条件は未判定。各出力セルにマッチした規則と根拠を割り当て、未定義、競合、明示dont_careを分ける。優先順位は明記された場合だけ適用。RTLの値で期待値を埋めない。大規模な直積は事前件数を表示し、分割・ページング・条件フィルタを提供。全件未評価を網羅済みにしない。pairwiseはテスト選択補助であり仕様の全条件確認の代替ではない。時系列、状態依存、CDCの条件は時点/domainを軸に追加し、組合せ表単独で到達性や進行性を証明しない。

## 同期FIFO例
現行の specs/fifo.md のREQ-FIFO-007はreset解除中の12組合せを明示する。resetを含めると状態3 × wr_en2 × rd_en2 × rst_n2 =24。reset中の12行はREQ-FIFO-005に基づく受付0/0、post occupancy=0。full状態の同時read/writeは0/1、post occupancy=DEPTH-1。empty同時は1/0。中間同時は1/1で不変。X/Zは現仕様でTBDであり別軸として示す。
デモの欠落表示は規則を意図的に除いた別シナリオに限る。実際のFIFO仕様のfull同時要求の欠落と主張しない。仕様原文の規範文でカバーされる行は、表の行がなくても自動で未定義とはしない。
次の対象はL2 MSHR（line一致、状態、waiter空き、FREE有無）、AXI（VALID/READY、owner、LAST、状態）、NoC（credit、send、return、lock）。

## 受入
DT-AT-01 12行/24行の件数と期待値を独立oracleで確認。
DT-AT-02 仕様規則の一部を取り除いた隔離fixtureで欠落候補、矛盾規則で競合を表示。
DT-AT-03 同一行の出力ごとに異なる欠落/根拠/検証状態を確認。
DT-AT-04 空白、0、保持、dont_care、X/Z、対象外を区別。
DT-AT-05 行/セルから仕様/RTL/パタンを逆引きし、版とprofileを維持。
DT-AT-06 条件追加・変更で新規行と旧承認の影響を差分表示。
DT-AT-07 大規模展開の中断や部分評価を明示。架空のPASSや仕様を生成しない。
DT-AT-08 不足のみ表示、2軸マトリクス、キーボード選択、CSV出力。実ブラウザで確認。

CSV 出力は保存先選択 API が利用できる環境で、現在のフィルタの全ページを順次書き込む。
中止・取得失敗時は書き込みを破棄する。API が利用できない環境では最大200行の部分出力を使用し、
走査範囲と出力件数を表示する。

## 10. M2詳細実装契約（v0.18、レビュー対象）
### 10.1 型と不変条件
Table: id, revision, componentRef, profileId, snapshotId, axes[], outputs[], rules[]。IDは空でない文字列、revisionは1以上。axes/outputsは各1以上、各配列内ID一意。Axis: id, label, phase(pre/sample/post), domainRef, partitions[]。Partition: id,label, predicateText, sourceAnchorRefs[], reviewState。M2のpredicateTextは説明であり実行しない。各partitionは人が排他性と全域性を確認する。未確認なら分母暫定。
Rule: id, selector（axisId→partitionIdの集合、未指定軸は全partition）, expectations（outputId→Expectation）, priority（整数またはnull）, priorityAnchorRefs[], sourceAnchorRefs[], reviewState。Expectation: kind=literal/expression/hold/dont_care/undefined/unknown, value（literalのみ必須、0/falseを欠落扱いしない）, text（expression必須）, sourceAnchorRefs[]。hold/dont_careは根拠必須。M2は式の意味同値を自動判定しない。
Case: id, tableId, selections（全軸を一つずつ選択）, applicability, reachability, stimulusLegality, cells[], evaluationDigest。各セルはoutputId, matchedRuleIds[], expectationCandidates[], specificationState, obligationRefs[], traceRefs[], evidenceRefs[], diagnostics[]。
applicability=applicable/excluded/unknown、reachability=reachable/unreachable/unknown、stimulusLegality=allowed/forbidden/unknown。禁止刺激でも拒否期待があれば評価対象。除外には人の承認と根拠が必要。DT-07は承認済み除外に限定する。禁止刺激、到達不能だけではDT-07を付与しない。
### 10.2 評価手順
1. snapshot/profile、参照、ID、軸とpartitionの存在を検証。不正な表は評価せず診断。
2. axis ID順、partition ID順で直積を遅延列挙。表示順は別設定。case keyはtable IDとソート済みaxis/partitionペアのcanonical JSON。SHA-256でIDを導出し原キーも保存。snapshotは評価版であり意味IDに含めない。
3. selectorの全条件が一致する規則を抽出。出力単位で候補を分離。未承認規則は候補欄のみ。
4. 承認済み候補なしなら根拠未確認。人が検索範囲を確認して初めて仕様未定義。単一の承認済みliteral/expression/hold/dont_careはdefined。undefinedは明示された未定義規約または人による検索範囲付き欠落確認を必要とし、unknownは未判定のまま。definedは仕様の記述状態であり実行PASSではない。複数の完全一致候補は根拠を併合。異なるliteralはconflict。異なる自然言語/式はneeds_review。優先規則は全競合候補に明示順位と根拠があり最高順位が一意の場合だけ適用。同順位で異値ならconflict。
5. 計画、実装リンク、実行、鮮度を既存24/20の規約で独立集計。セルのdefinedはPASSを意味しない。
### 10.3 UIと操作
初期表示は全行、軸順は登録順、固定列はcase IDと状態。行クリックは詳細、セルクリックは該当期待と原文を選択。矢印キーでセル移動、Enterで根拠、Escで詳細閉鎖。フィルタ変更で選択が消えたら詳細に非表示理由を残す。CSVは現在フィルタの全行を対象とし、部分出力なら明示。式注入対策として文字列先頭の =,+,-,@ をエスケープする。
### 10.4 異常・試験
DT-D01 重複ID/不明partition/空軸を拒否。DT-D02 literal 0、false、hold、undefinedを区別。DT-D03 競合規則に根拠のない順位を設定しても解決しない。DT-D04 行順変更でID不変。DT-D05 禁止刺激の拒否期待を除外しない。DT-D06 24行の固定oracleと照合。DT-D07 snapshot変更時に旧結果をstale表示。DT-D08 途中ページで中断し再開して欠落・重複なし。

## v0.25 横断整合
Reviewの有効性は19の規範に従いCoreが導出する。拡張型の承認対象と正式schemaはREV-02Aで確定する。入力のreviewStateだけで承認しない。

## v0.26 追加型の統一候補

### ケースの手動判定

セル詳細から適用範囲、到達可能性、刺激合法性を個別に記録できる。確認者、理由、解決済み Anchor ID を入力し、原文確認後に記録する。判定は snapshot・profile・候補版・ケースに固定し、競合時は再表示する。対象外のみ不足フィルタから除く。到達不能や禁止刺激だけでは除外しない。判定は実行証跡を生成しない。`python -B -m unittest discover -s tests -p test_decision_case_review.py` で検査する。

### ローカル決定表候補の編集

候補評価画面の「候補を編集」で条件軸・区分・出力・規則を編集できる。規則の条件は区分を複数選択し、期待値は出力ごとに編集する。JSON直接編集も利用できる。保存時に参照と規則を検査し、理由付きの版をローカル SQLite に追記する。保存候補は画面から再評価できる。元の仕様とプレビュー元ファイルは変更しない。元の版が変わった場合は明示的に再確認して保存する。候補の承認と正式な決定表への取り込みは未実装。フォームの限定回帰検査は `node tests/decision_editor.mjs`。
[組合せ検証機械可読データ契約](combination-record-contract.md) と candidate schema を参照。旧フィールド列挙は設計経緯として保持し、候補実装では新契約を使用する。既存正本schema v1への正式統合は未完了。

### 保存候補の差分

「保存候補の差分」で条件座標の追加・削除件数と例、軸・出力・規則の変更、
基準版のローカル承認を確認できる。座標は軸と区分の ID で比較する。
例は各20件まで、変更詳細は各20件まで表示する。保存候補には基準版の承認を引き継がない。
対象試験は `python -m unittest discover -s tests -p test_decision_diff.py`、
`python -m unittest discover -s tests -p test_decision_drafts.py` と
`python tests/browser_decision_rule_review.py` を使用する。

### 決定表の検索

ケース ID、軸 ID、区分 ID、出力 ID、適用規則 ID を部分一致で検索できる。
区分フィルタと不足のみ表示を併用でき、検索・マトリクス・CSV は同じ範囲を使用する。
一度の応答で最大1000行を走査する。一致が0件でも次の位置がある場合は「次へ」で走査を継続する。
検索の限定試験は `python -B -m unittest discover -s tests -p test_decision_table.py` を使用する。

決定表と2軸マトリクスは表内のTab停止位置を1箇所に保つ。矢印キーでセルを移動し、
Enterで根拠を表示する。マトリクスの矢印移動は未登録セルを飛ばす。


### 正規形式の決定表候補

正規決定表の「候補を編集」では、元レコードを複製した JSON を編集する。
保存時に正規スキーマ、ID、profile、snapshot、参照を検査し、ローカル SQLite に版を追記する。
原文や承認状態は変更しない。元レコードまたは snapshot が変わった場合は再照合が必要となる。
保存候補の評価は未承認としてページ表示する。

ローカル候補用の追加経路は `/api/v1/decision-record-draft`。
GET は `snapshot, table` を必須とし、`revision, start` を同時に指定すると評価ページを返す。
差分は `diff` に保存版を指定して取得する。元レコードと直前候補の変更、
座標・規則・ドメイン制約、承認の非継承を表示する。
評価時には `size, filter, gaps, q` を指定できる。保存後は比較画面で候補を表示し、
原文への移動、絞り込み、CSV を利用できる。候補の判定・承認は正規レコードと分離する。
POST は `snapshotId, tableId, baseDigest, revision, table, reason, rebase` を受け取る。
既存のプレビュー候補 API と正規スキーマは変更しない。版競合は 409 を返す。
この経路はローカル候補の編集専用で、正式承認や原文への反映は別工程となる。
