# v0.99a 実装準備トレーサビリティ台帳・機械検査（試行）

基準commit: `42a70ba63be2878ca0f3a9266b8b749454333973`（v0.99）。正式仕様凍結ではない。v0.99のG0/G5・XREV2-001/016に対する最初の実行可能な管理基盤。

## 作成物
- [readiness-trace-matrix.json](../../docs/readiness-trace-matrix.json): 要求/受入/DEV/REMの候補対応、宣言位置、基準blob SHA、MVP適用範囲、未レビュー・未実行状態。
- [tools/validate_readiness_trace.py](../../tools/validate_readiness_trace.py): Python標準ライブラリのみ、読取型検査。依存やOS・製品技術を正式選定するものではない。
- [tests/readiness/test_validate_readiness_trace.py](../../tests/readiness/test_validate_readiness_trace.py): 検査ツール自身の正常・故障注入試験。
- [readiness-trace-baseline-result.json](../../tests/readiness/readiness-trace-baseline-result.json): 今回の実行結果、未対応の逆引き一覧。

## 対象と結果
今回の限定抽出対象は01 PRD、03 UI、同期FIFO正本のREQ-FIFO、05 AT、11 DEV、33〜36 DT/OPC/EXP/GREVのAT/D、remaining-work.json。AGENTS、round1、v0.97、v0.99判定を含む14ソースのblob SHAを固定。IDの出現回数ではなく、対応する明示的な宣言形式を抽出する。

|種別|件数|結果|
|---|---:|---|
|要求|48|PRD 24、UI 16、REQ-FIFO 8。MVP 38、部分4、後続5、適用未決1|
|受入|96|05の30、33〜36の66。MVP 71、部分15、後続10|
|DEV|20|11の依存と照合、12 wave、循環0|
|REM|55|MVP 31件をDEVに対応、後続24件のMVP誤混入なし|
|要求→受入候補リンク|130|対象要求への参照。受入が十分なことは保証しない|

受入86件（MVP/部分）にはDEV/REM候補を割り当てた。後続10件は対象段階を明示し、MVPのDEVに結ばない。DEV-001/003/018の別証拠（技術SP、独立DUT/oracle、再現導入）を消さない。既存マッピングv0.97に沿いREMの全31件の結合を検査し、共有REMを二重完了としない。

**残留する明示要求IDへの逆引き欠落は52受入ID（MVP/部分44、後続8）。** 33〜36の詳細仕様等にある受入を、上位PRDの曖昧な紐付けだけで埋めない。リストは結果JSONに出力。次に各詳細節の具体義務へ対応させ、既存IDがない場合は候補要求IDを追加提案し、契約管理者の承認を得る。52件はこの限定台帳内の参照不足で、製品不具合52件という意味ではない。

## 適用範囲・非合格の扱い
- round1 REV-04の部分案を機械化。DTの16件はMVP。OPC-D03は異domain同edge誤登録の拒否まで、OPC-D06/OPC-AT-08は高次手動登録、探索範囲表示まで。EXPはM2有限手動/決定論範囲に限る。巨大分母の精度計算は全列挙を要求しない。
- UI-006 (3pane SHOULD) の段階未決を維持。UI-010は承認済み解決済み直接リンクの自動移動と候補のみのchooserを分離。FIFOは正常12+reset前状態別12の24条件を維持。24行の受付表だけではpointer/data/物理memory書込禁止・wrapを証明しない。
- rowのreviewState=unreviewed、verdict=not_runを固定。既存REMは全open。この版で承認・DUT合格を記録する機能は提供しない。
- PRD-019はSVA部分のみMVP、PRD-021は手動適用/漏れ候補のみMVP、PRD-023はCSV/JSON等の範囲をM2候補とし詳細出力範囲は未決。これらはレビュー対象候補であって正式規範変更ではない。

## 検査規約
宣言ID集合の欠落・重複・余剰、source位置とblob SHA、未知参照、適用受入の未割当、MVP/後続境界、部分範囲の誤昇格、UI-006未決、DEV依存・循環、v0.97 REM対応、DEV⇔AT/REMの相互参照、候補の偽承認・偽PASSを検査。現時点では明示要求への受入逆引き欠落を報告するが、未承認候補として構造検査そのものは通過可能。厳格準備判定は未承認なので必ず未達。

再現コマンド（repo root）:
```sh
python3 tools/validate_readiness_trace.py
python3 -m unittest discover -s tests/readiness -v
python3 tools/validate_readiness_trace.py --strict-readiness
```
WindowsでPython launcherを使用する場合は `py -3` で置換する想定（Windows実行は未確認）。
- exit 0: 限定された構造検査PASS。製品や正式仕様の合格ではない。
- exit 1: 構造・読取・形式等の異常。
- exit 2: strictかつ構造正常でも正式準備未承認。これをPASSに変換しない。

## 実際の試験
2026-12-17 JST、Linux/Python 3.12.16、GitHubから取得した14ファイルの生byte Git blob SHAを照合しローカルで実行。構造検査PASS（errors=[]）、formalReadiness=NOT_READY。unittest 18/18成功。異常ケース: ID欠落/重複、未知DEV、受入未割当、後続/部分範囲の昇格、UI未決の昇格、後続REM混入、依存循環、逆参照切断、REM対応ずれ、偽PASS/偽承認、宣言位置ずれ、原本変更＋新ID、JSON key重複。正常候補とstrict exit 2も確認。

既存97契約テストファイルの実行基盤は未整備。RTL/DUTシミュレーション、SV/Markdown span実装、本番API、OpenAPI validator/DDL migration、性能測定、GitHub CIはこの版では未実施。単純な宣言形式の抽出器であり、全Markdown、別形式・自然言語の要求、意味矛盾、全enum/API/DB参照を保証しない。候補台帳自体を完全仕様・独立レビュー済みと称しない。

## 次の順序
1. 52件の明示要求逆引きの補完、33〜36節単位のrequirement inventory、03以外のGUI・Core・CLI/DB/API詳細章を追加。パーサが非対応形式を無言で取りこぼさない拡張。
2. 既存97契約テストを実行可能runner・参照計算・未実装に分類し再現runner/生ログを作る。
3. TaskManifestの正式手前の候補validator、readSet/writeSet・基準SHA・重複claim・テスト証跡の検査。CI起動は設計/実行環境の確認後。
4. G1〜G3の独立作業、G5契約差分と独立レビュー。XREV2-001/016およびREMは閉鎖しない。

既存仕様・機械契約・fixtureを変更せず、追加ファイルに限る。v1.00正式採用は延期。
