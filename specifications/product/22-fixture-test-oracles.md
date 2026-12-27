# 22 評価用fixture・テストオラクル仕様 v0.4

## 1. 正本
examples/sync_fifo/specs/fifo.md をMVP評価の規範文書とする。05/11のサンプル説明を具体化したもの。同期reset・非fall-through・full同時read/writeのread優先を維持。RTLとSVAは今後実装。実装から期待値を逆算せず、以下の独立した論理キューをoracleにする。

## 2. 参照モデル
各edge前にQを保持。rst_n=0なら受理なし、Qを空にし、pointer/rd_valid/rd_dataを0とする。rst_n=1ならoldQ長を基にwrAccept/rdAcceptを独立計算し、受理readではoldQ先頭を応答、受理writeではtailへ追加。両受理時も応答は旧先頭。pointerは受理時に独立wrap。rd_validはそのedgeでのread受理、rd_dataは非受理時保持。occupancy=Q長。内部memoryの物理内容保持は別のchecker/Assertionで確認し、論理キューだけで物理write禁止を証明しない。

## 3. パタンと最低checkpoint
|ID|要求|前提/刺激|期待|
|---|---|---|---|
|VP-FIFO-001-01|001/008|A,B,Cを受理write後にread|A,B,C順、validと応答時点|
|VP-FIFO-002-01|002|空でread|rd_accept=0、read pointer保持、rd_valid=0|
|VP-FIFO-003-01|003|満杯で単発write|受付0、wr_ptr保持、memory writeなし|
|VP-FIFO-003-02|003/004|満杯、readなしで3edge write|各edge受付0、ptr/occupancy保持、memory writeなし|
|VP-FIFO-003-03|003/004/007|満杯でread/write同時|readのみ受付、occupancy=DEPTH-1、write pointer保持|
|VP-FIFO-004-01|004/007|中間でread/write同時|双方受付、occupancy不変、旧先頭応答|
|VP-FIFO-005-01|005|中間状態でreset+要求|受付0、状態/出力初期化、旧データ無効|
|VP-FIFO-005-02|005|満杯でreset、解除後write/read|空から再開、旧データ応答なし|
|VP-FIFO-006-01|006/001|連続受理で両pointerを2周以上|wrap、範囲内、順序維持|
|VP-FIFO-007-01|007/002|空でread/write同時|writeのみ受付、occupancy=1、rd_valid=0|
|VP-FIFO-007-02|007/004|DEPTH-1からwrite、次edge write|full遷移、次のwrite拒否|
|VP-FIFO-008-01|008|受理read、次edge要求なし|受理edge後valid=1、次edge後valid=0、data保持|
各行はパタン設計の最低条件。実際のrecordには各期待を独立checkpointとして定義。全12行の受付表は別の表駆動テストで確認。random testは固定seed、全刺激と判定を再現可能にする。各テストは検査したcheckpoint IDを明示。

## 4. サイクル正解ベクタ（default DEPTH=8）
初期Q=[A,B,C,D,E,F,G,H]、wp=0、rp=0、rd_data=0、rd_valid=0とする（setupで実際に8回write受理）。A〜Hは相異なる32bitデータ、X/Yも別値。
|edge|rst_n|wr_en|rd_en|wr_data|pre occ|wr_acc|rd_acc|post occ|post wp|post rp|post valid|post data|
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
|0|1|1|0|X|8|0|0|8|0|0|0|0|
|1|1|1|1|X|8|0|1|7|0|1|1|A|
|2|1|1|0|Y|7|1|0|8|1|1|0|A|
|3|1|0|1|-|8|0|1|7|1|2|1|B|
|4|0|1|1|X|7|0|0|0|0|0|0|0|
|5|1|1|1|Y|0|1|0|1|1|0|0|0|
|6|1|0|1|-|1|0|1|0|1|1|1|Y|
|7|1|0|0|-|0|0|0|0|1|1|0|Y|
E[4]のresetは論理キューを廃棄、E[5]はemptyの同時要求なのでbypass禁止。pre/postはサンプル仕様の定義に従う。上表は期待値でありシミュレーション実績ではない。

## 5. トレースの正解データ
REQ-FIFO-003を受付・pointer保持・memory write禁止の3 leafへ分解し、各leafの原文spanと親を登録。RTL実装後、受付式、pointer更新条件、memory write条件の正解範囲を独立レビューで確定。occupancyは004と007にも関係するため、多対多例とする。SVA受付条件だけでは003全体を充足しない。
原文/RTL/SVA/パタンの実際の内容hashと独立span oracleを保存。生成したASTのspanを期待値に流用しない。モックアップの行番号と実fixtureの行番号が違っても実ファイルを優先。

## 6. 故障注入ケース
|ID|故障|検出期待|
|---|---|---|
|MUT-01|受付条件 !full を full へ|構文変更stale + 機能テストFAIL|
|MUT-02|write pointerをwr_enのみで更新|保持checkpoint FAIL|
|MUT-03|memory write enableをwr_enのみで制御|memory write禁止checkpoint FAIL|
|MUT-04|同時read/writeでoccupancy+1|中間同時動作FAIL|
|MUT-05|full時同時writeを受理|007の優先条件FAIL|
|MUT-06|empty時read bypass|007/008 FAIL|
|MUT-07|wrap条件の誤り|境界/順序/範囲FAIL|
|MUT-08|resetでrd_valid保持|reset FAIL|
|MUT-09|SVA前件のfullを!fullへ|関連付けstale、意味レビュー候補。解析だけで機能FAILと断定しない|
|MUT-10|正しいRTLの前にコメント10行|位置更新、機能結果は変更なし|
|MUT-11|同一構文複製/削除|ambiguous/missing、誤ジャンプなし|
|MUT-12|PASSログの版を変更、証跡削除|stale/欠損、現行成功に算入しない|
機能mutationは実際のシミュレータとoracleを使用して検証する。リンク/構文検査だけで機能誤りを検出できたとは称さない。

### 2026-12-18 実行記録

`python -B tests/run_fifo_decisions.py --sva --report .sael-cache/fifo-decisions.json`

WSL2 Linux、Verilator 5.052 で実行した。固定期待値 24 行の受付と post 状態、12 パタンの scoreboard が正常 RTL で成功した。SVA は既存の Verilator 用メモリサンプリング変換を使用した。`rd_data` の参照先を次の pointer に変えた隔離コピーでは 24 行の受付・post 状態を通過し、`rd_valid` が立った状態で `VP-FIFO-001-01 CP-01 data order` が失敗した。故障版の結果は実証跡の PASS に登録しない。

期待値 SHA-256 は `0cb0b0c17a276d6dfeaeccdb22653968d4c169bfc4571e32f8c5e14907c82d9a`、RTL SHA-256 は `248e05ad2670443fb0e48d30da38a4015cffd325c79c97aa4eb74bef6a87d7ad`。独立した人による期待値の査読と SVA の全前件カバレッジは未確認。コンパイラ名が異なる環境では `--make-arg=CXX=g++ --make-arg=LINK=g++ --make-arg=AR=ar` を指定できる。

### 行動故障注入の追加実行

`python tests/run_fifo_decisions.py --mutations --make-arg=CXX=g++ --make-arg=LINK=g++ --make-arg=AR=ar`
を WSL2 Linux の Verilator 5.052 で実行した。[結果](../../evidence/core/fifo-mutations.json)では正常版の24行と12パタンが成功し、MUT-01〜08およびデータ順序故障がそれぞれ期待した行動検査で失敗した。故障版は一時ディレクトリに生成する。ビルド失敗や異常終了は検出成功に数えない。この実行では SVA を無効とし、SVA 自体の網羅性は判定しない。

MUT-09〜12 は解析層の検査であり、`python -B tests/test_fifo_analysis_mutations.py`（Windows、シミュレータ不使用）で確認する。MUT-09 は SVA アンカーの未解決（ANC-001）と成果物 stale になるだけで機能 FAIL にはしない。MUT-10 は範囲が10行ずれて解決する。MUT-11 は複製で ambiguous、削除では候補なし（実装の状態は `missing` ではなく `changed`）。MUT-12 は入力版の不一致で stale、証跡削除で現行成功に算入しない。

### 2026-12-24 Linux での再現

`python tests/run_fifo_decisions.py --mutations --compare evidence/core/fifo-mutations.json --report <出力JSON> --log-dir <出力フォルダ> --review-packet <査読依頼JSON>`

Linux（公式タグから build した Verilator 5.052、Python 3.13）で、上の記録と同じ固定期待値24行と故障9種（データ順序故障、MUT-01〜08）を再実行した。`--compare` は各実行の終了コード、最初の FAIL 行、行・checkpoint の観測行を記録と1行ずつ照合し、1件でも違えば終了コード1で止まる。今回は差分なしで[再現した](../../evidence/core/fifo-mutations-linux-reproduction.json)。Debian 版 Verilator 5.020 でも差分はなかった。記録の期待値と RTL の SHA-256 は CRLF の作業ツリーで計算されており、LF の作業ツリーとは改行だけが異なる。照合結果は `line_endings_only` と表示し、改行を LF にそろえた `oracleLfSha256`・`rtlLfSha256` も残す。

正常対照と故障対照は `--log-dir` で[正常ログ](../../evidence/core/fifo-linux-reproduction/normal-operation-log.json)と[故障ログ](../../evidence/core/fifo-linux-reproduction/fault-operation-log.json)に分け、どちらも SVA を無効にした実行である。SVA 前件の到達回数は `python tests/run_fifo_sim.py <新規ディレクトリ> --coverage` の[別ログ](../../evidence/core/fifo-sva-antecedents-linux.log)と[集計](../../evidence/core/fifo-sva-coverage-linux.json)に分けた。前件14種の到達回数は既存の記録と一致した。`--review-packet` は24行を `awaiting_independent_review`・`unreviewed` のまま書き出す[査読依頼](../../evidence/core/fifo-oracle-review-request.json)で、DUT の結果を期待値の査読に数えない。独立した人による査読は未実施。

`coverage` 種別の JSON 成果物として `posedge_antecedent_hits` レポートを登録すると、Workbench の「前件カバレッジ」でヒット数と未ヒット項目を確認できる。表示は登録原文の値であり、実行の真正性や現行版への適合性を独立に判定しない。[FIFO 実行結果](../../evidence/core/README.md)に計測範囲を示す。

SVA 原文を選ぶと、同名の `assert` 候補を検索して原文の範囲を表示できる。同名だけでは実行時の対応を保証しない。重複候補は個別に選択する。

故障を限定して実行する場合は `python -B tests/run_fifo_decisions.py --mutation MUT-02 --mutation MUT-06`
のように指定する。正常版と指定した故障だけを隔離実行する。データ順序の故障は
`--mutation DATA-ORDER` で選択できる。行動故障の選択実行では `--sva` を併用しない。

## 7. 将来の複雑fixture
M3で非同期FIFO（domain/Gray同期、独立reset方針）とAXI Arbiter（複数channel/lock/公平性）を追加。M5でL2 Cache/MSHR、NoC/creditを追加。既存プロジェクトの回路を無断転用しない。各fixtureは仕様→RTL→パタン→SVA→実証跡の正解を別途レビューする。
