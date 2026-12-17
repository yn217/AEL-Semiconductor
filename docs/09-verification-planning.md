# 09 検証パタン・検証計画・証跡仕様 v0.2

検証パタンとは、仕様を検証するために必要な前提、刺激、期待結果、観測点、適用構成を記述した検証設計の単位。UVM test名やテスト実行回数と同一視しない。

## 1. 検証計画の構造
Requirement leaf -> Acceptance criterion -> Verification obligation -> VerificationPattern -> Checkpoint -> Implementation/Evidence。
Acceptance criterionは仕様の判定単位、obligationは観点と適用条件を加えた検証義務。Patternは複数義務を満たせるが、どのcheckpointがどの義務を確認するかを明示する。逆に1義務を複数パタンで確認できる。
初期02のVerificationPatternは維持し、acceptance/obligation/checkpoint IDを追加する。MVPは手動登録・閲覧・リンクと不足判定。AI生成/EDA自動連携は段階導入。

## 2. パタンの形式
```yaml
schemaVersion: 1
id: VP-FIFO-003-02
kind: VerificationPattern
title: Full状態で連続書込要求
revision: 1
lifecycle: draft
owner: verification
requirements: [REQ-FIFO-003-A, REQ-FIFO-003-B]
viewpoints: [boundary, backpressure]
profiles: [default]
method: simulation
preconditions:
  - id: PRE-01
    text: "rst_n=1, occupancy=DEPTH, rd_en=0"
stimulus:
  - id: ST-01
    event: "posedge clk"
    repeat: 3
    action: "wr_en=1, rd_en=0"
expected:
  - id: CP-ACCEPT
    stimulusRef: ST-01
    timing: "each sampled cycle"
    expected: "wr_accept == 0"
    observables: [wr_accept]
    obligationRefs: [OB-FIFO-003-A-BND]
  - id: CP-PTR
    stimulusRef: ST-01
    timing: "after each state update"
    expected: "wr_ptr unchanged"
    observables: [wr_ptr]
    obligationRefs: [OB-FIFO-003-B-HOLD]
```
パタン全体のrequirementsはcheckpointから参照する要求の集合と整合させる。例えばCP-PTRの参照先義務を登録し、その要求REQ-FIFO-003-Bまで追跡できることを検査する。データ保持やoccupancy確認は別checkpointとして追加する。自然言語の式は自動実行しない。
IDはstep/checkpoint内でも安定。手段: simulation/formal/static/inspection/performance。制約・環境仮定・刺激禁止条件、必要観測点、終了条件を明記。期待の適用時点はbefore sample / sampled edge / after update / N cycles / bounded eventually 等を区別。非同期イベントは別clock domainを指定する。

## 3. 観点ライブラリ
|観点ID|対象|最低限検討する条件|
|---|---|---|
|FUNC|基本機能|各operation、入出力、状態更新|
|BND|境界|0/1/MAX-1/MAX、遷移直前直後、wrap|
|CONC|同時動作|受理/拒否の組合せ、優先順位|
|RES|資源|full/empty、allocation/free同時、枯渇回復|
|BP|バックプレッシャー|単発/連続停止、再開、データ保持|
|SEQ|順序|重複/欠落/順序変更、ID別|
|FSM|状態|全合法状態・遷移、禁止遷移、到達不能理由|
|RST|リセット|各状態、実行中reset、解除直後、部分reset|
|ARB|調停|競合、優先、fairness、飢餓|
|ERR|異常|不正入力、ECC、timeout、回復|
|CFG|構成|パラメータ端点、無効設定、組合せ|
|CDC/RDC|非同期|domain境界、同期方式、reset順序|
|CLK|クロック|停止、再開、gating条件|
|PWR|電源|isolation、retention、power state|
|PERF|性能|throughput、latency、負荷、計測窓|
|END|終了条件|未完了transaction、残留状態|
観点は規則の適用性を判断してから展開。対象外には理由と承認者、未決は別状態。すべての要求に全観点を強制適用しない。各観点はversion付き。新規観点導入で既存判定を無断に変更しない。

## 4. 検証漏れの探索
要求の受入条件からcondition partitionを作成する。booleanはtrue/false/不適用、数値は同値分割/端点、状態は状態と遷移、同時イベントは許容される組合せ、時点は前/当/後。4-state/X、非同期、構成、エラーを対象仕様に応じて追加。到達不能や仕様未定義の組合せをPASS扱いにしない。
AIへの処理単位は「全仕様から50件」ではなく、leaf要求×受入条件×観点×profileの未処理キュー。各タスクで入力版、対象条件、候補、根拠、未決を保存。重複候補は正規化した刺激/条件/期待/適用範囲で検出し、人が同値性を確認する。LLMの出力数を終了基準にしない。
完了判定は全義務に対応パタンまたは承認済みNAがあること、全適用パタンのcheckpointが定義されること、必須実装リンクと証跡の不足が一覧化されること。未知の仕様不足や検証観点をゼロと証明するものではない。
MVPでは観点/義務を手動作成し、一覧、欠落チェック、エクスポートを実装。生成AIによる自動展開は後続。

## 5. 実装とのトレース
Pattern -> UVM test/sequence/task、刺激コード、checker/scoreboard、SVA property、coverpoint/cross。role = setup/stimulus/check/observe/cover。checkpoint単位でcheckerと判定根拠を指定。テスト本体の存在だけで期待結果確認済みにしない。
SVAが同じ要求の一部を確認する場合は対象checkpointのみリンク。Assertionのattempt 0/vacuous successは必要情報が取得可能な場合に別表示、取得できなければ不明。coverpoint hitと要求の正しさを同一視しない。Formalはassumptions、bounded/unbounded、proof status、depth、counterexample参照を持つ。

## 6. 証跡取り込み
manifestの必須項目: run ID、profile、tool/version、RTL/spec/verif/trace revisionまたはhash、compile options digest、seed、開始/終了日時、artifacts、checkpointごとの結果と根拠、coverageの出所。
checkpointResult = {checkpointId, status, observation?, artifactId, span?, reason?, evaluatedAt}
status=pass/fail/not_run/inconclusive/blocked。パタン結果は適用必須checkpointのうちfailあり→fail、全pass→pass、それ以外→incomplete（個別状態を保持）。全てNAの場合はNA。run exit 0だけならinconclusive。複数run/seedを組み合わせる場合は事前に集約ポリシーを承認。
同一runId+同一manifest hashは冪等。runId同一でhash相違なら競合。ログ範囲や成果物hashが一致しなければ証跡不明または破損。古い証跡を残し、現行版の判定に混ぜない。

## 7. Workbench連携
Verification Plan画面は要求、受入条件、観点、義務、パタン、checkpoint、実装、証跡を表で確認できる。義務行の「仕様とパタンを比較」から比較ビューへ戻り、左に仕様原文、右に対象パタン/checkpointを表示する。checkpointがない行は右側に「対応パタンなし」と理由を表示する。windowed snapshotでは選択要求と関連Trace・Anchor・パタンを遅延取得してから両ペインを表示する。適用除外は理由が必須。
計画充足率（義務に対する承認済みパタン）、実装リンク充足率、実行率、結果PASS率、測定coverageは個別列。各数値の分母と除外をドリルダウンできる。

## 8. 受入基準
VP-AT-01: 1要求から複数観点、複数パタンを表示し、個別checkpointの期待とRTL/SVAを確認。
VP-AT-02: 未定義観点、承認なしNA、未リンク期待、未実行を区別。
VP-AT-03: test成功かつcheckpoint未評価ならパタン成功にしない。
VP-AT-04: full時の同時read/writeとreadなしを別パタンにし、occupancy期待を区別。
VP-AT-05: 一部checkpoint失敗でパタンFAIL、古い結果/DEMOは現行実績から除外。
VP-AT-06: 証跡再取込が冪等、競合や欠損は検出。

## 実測機能カバレッジ

EvidenceRun の任意フィールド `coverageMeasurements` に、要求 ID、測定名、coverage 成果物 ID、contentHash、covered/total の bin 数を記録できる。成果物は run の artifacts に登録し、測定時の内容ハッシュを照合する。測定値は取り込み元の報告値で、SAEL は EDA の bin 集計を再実行しない。

現行入力に一致する real/imported run のみ表示する。synthetic、stale、無効な測定は集計しない。分母ゼロは N/A。複数 run は合算せず、実行の PASS 判定にも使用しない。Workbench の検証表から測定名と run を確認できる。試験は `python tests/test_evidence.py` と `python tests/viewer_functional_coverage.py`。

## v0.31 検証義務抽出・網羅性台帳
[詳細仕様](verification-obligation-discovery-contract.md)。 原文棚卸し、17観点ID、条件分割、永続キュー、独立レビュー、分母と完了ゲートを定義。候補契約、正式統合・試験未済。
