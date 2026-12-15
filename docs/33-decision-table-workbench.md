# 33 組合せ検証・仕様漏れ探索 Workbench（Decision Table）v0.8

## 目的
真理値表のように入力条件・内部状態・構成・同時イベントの組合せを行として展開し、期待動作が仕様書に定義されているか、RTLの実装、検証パタン、checker、実行証跡が対応しているかを個別に確認する。単なるテスト一覧ではない。既存の24の検証義務モデルを具体化する。MVPでは小規模な手動定義の組合せ表と双方向比較を優先し、SAT/SMTによる自動分割や大規模解析は後続。

## 動作組合せとの関係
本書は単一サンプルの条件表を中心とする。複数機能動作の同時成立、前後関係、実行中重複、中断、資源競合は[34](34-operation-combination-workbench.md)で別に定義する。両ビューを組合せ検証のタブとして提供し、真理値表だけで完了としない。

## 画面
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
|DT-07|根拠付き禁止条件、到達不能または対象外|灰斜線「対象外」|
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
