# 25 設計制約・EDA結果トレーサビリティ仕様 v0.5

後続拡張（M5中心）。SDC/UPF/STA/CDC/物理設計を再実装せず、仕様上の要求値と既存EDA成果物の対応を管理する。実装済みの数値制約は次節を参照。以降の詳細フィールドは拡張案を含む。

## 数値制約と CSV 証跡

Requirement の `edaConstraints` に ID、metric、operator、value、unit、scope、mode、corner、domain、conditionsDigest、profiles を登録する。EvidenceRun の `edaMeasurements` は同じ条件に artifactId、contentHash、sourceLine、method を持つ。conditionsDigest は測定条件を正規化した JSON の SHA-256 とし、比較する双方で同じ正規化規則を使う。

登録済みの CSV Artifact と EvidenceRun テンプレートを使用する。CSV の列順は `id,requirementId,metric,value,unit,scope,mode,corner,domain,conditionsDigest,method`。method は measured または model。テンプレートには対象 Artifact を含め、入力digest、ツール版、日時、runId を記録する。

```powershell
python eda_report.py --project <project> normalize --template run.json --artifact ART-REPORT --output candidate.json
python sael.py --project <project> evidence import candidate.json --dry-run
python eda_report.py --project <project> compare --requirement REQ-EXAMPLE
```

確認後に既存の evidence import で登録する。Workbench の「EDA 制約」で条件・測定値・余裕・原文行を確認できる。条件や次元が異なる結果は比較不能。モデル、合成データ、旧版は情報表示に限定する。cycleと時間の変換は暗黙に行わない。CSVは1行1測定、最大10,000行。商用ツール固有の生レポート形式や Tcl/UPF 実行は未対応。

## SARIF 診断

Lint、CDC、RDC等のSARIF 2.1.0を登録済みlog Artifactから取り込める。

```powershell
python sarif_adapter.py --project <project> --template run.json --artifact ART-SARIF --category lint --output candidate.json
python sael.py --project <project> evidence import candidate.json --dry-run
```

確認後は通常の evidence import を使用する。Workbench の「EDA 制約」内の「EDA 診断 / SARIF」で分類、規則、メッセージ、原報告JSON位置、解決できたRTL位置を表示する。抑制情報がある診断も表示する。診断の存在や空の一覧からCDC等の安全性は判定しない。

単一の自己完結したrun、16 MiB、10,000結果までを対象とする。ツール名・版はテンプレートと照合する。登録済み相対パスを解決できない位置は未解決とする。複数位置は件数を表示し、先頭位置のみ関連付ける。

## SDC 静的参照

登録済み `.sdc` Artifact を Workbench の「EDA 制約」から開き、「SDC 制約一覧」でコマンド、原文行、selector を確認できる。索引はバックグラウンドで構築し、100件ずつ表示する。

```powershell
python sdc_inspect.py --project <project> --artifact ART-SDC
```

`syntax_only` は構文上の抽出、`dynamic` は変数や未対応の置換を含む式、`unsupported` は未対応コマンドを示す。Tcl、source、条件分岐は実行しない。selector の実オブジェクト解決にはEDA側の結果が必要。入力32 MiB、50,000コマンドまでを対象とする。

## 1. 制約モデル
Constraint: id, requirementRefs, scope, metric, operator, limit, unit, profile, mode, corner, conditions, measurementMethod, sourceAnchor, revision, lifecycle。
Measurement: metric, value, unit, scope, profile, mode, corner, tool/version, runId, sourceArtifact, anchor, configDigest, provenance, status。
Mode/Corner: clock、電圧、温度、process、RC corner、ライブラリ版、ケース解析、power state等。PVT条件未登録の結果を無条件に比較しない。

## 2. 対象
|領域|仕様|実装/制約|証跡|
|---|---|---|---|
|クロック|周波数、周期、関係、gating|RTL、SDC、CTS設定|STA/CTSレポート|
|タイミング|setup/hold、latency、skew|SDC、例外|STAパス、WNS/TNS等|
|消費電力|平均/ピーク、idle、mode|ICG、UPF、設計構造|power解析、activity|
|面積|面積上限、SRAM/logic内訳|RTL、合成/配置|面積レポート|
|CDC/RDC|domain、同期方式、reset順序|RTL、制約|CDC/RDCツール結果|
|低電力|power state、isolation、retention|UPF、RTL|低電力検証/構造check|
|性能|帯域、IPC、latency、負荷条件|アーキテクチャ、RTL|性能モデル/シミュレーション|
|Lint|禁止構文、設計規約|RTL、設定|Lint診断|
適用対象: block/IP/SoC/instance/path/port/signal/domain。計測単位と集計範囲を固定。ブラックボックスを含むか、SRAM/clock tree/physical-only cell等の扱いを記録。

## 3. SDC / STA
SDCの原文行とTcl command範囲を保持。create_clock/create_generated_clock、set_clock_groups、set_false_path、set_multicycle_path、set_input/output_delay等の対象selectorをトレース。Tclを安全なデータとして読み込むだけでは動的生成された制約を解決できないため、EDAが出した解決済み制約一覧と区別。任意TclをSAEL内で実行しない。
STAのrunに netlist/SPEF/SDC/library/clock/mode/corner digestを記録。各pathはstartpoint/endpoint/checkType/slack/clock group、report位置を持つ。setupとhold、worstとtotalを混同しない。false/multicycleの理由と対象を仕様に結び付け、例外件数だけで安全と判定しない。
制約変更でどのpath/clock/domainの結果が要再評価か候補を表示。既存EDAの解析を優先する。

## 4. UPF / 電力
PowerDomain、SupplySet、PowerState、Isolation、Retention、LevelShifterの仕様意図とUPF/RTLの関係を管理。ツールが解決した実domainと宣言を区別。UPFの動的Tcl評価は外部EDAで行う。電力はdynamic/leakage/total、平均/ピーク、活動率、計測窓、mode、voltage/temp、netlist版、単位を保存。
例: idle時5mW以下という仕様に対し、通常負荷で4mWの測定値があってもidle条件不一致なら比較不能。clock gatingによる削減率は同等条件のbaselineと比較する。

## 5. CDC/RDC
仕様上のdomain、同期方式、同期段数、バス転送方法、reset順序と、RTL構造/ツール診断を結び付ける。2-FF/3-FF、pulse synchronizer、Gray pointer、async FIFO等は仕様・構造に応じた適用判断。実装名だけから安全性を判定しない。
diagnosticには source/destination domain、crossing path、tool rule、severity、waiver、証跡版を保持。waiverは対象path/設定/理由/承認者/期限。既存ツールの分類とSAELの統合表示を分離。
CDC PASSはSTA、機能検証、metastability率保証と同義ではない。

## 6. 面積・性能
面積はlibrary cell areaと配置領域面積を別metric。logic/SRAM/IO/physical-onlyを区別。階層のinclusive/exclusive集計を明示し二重計上しない。
性能はclock、bus幅、transaction size、負荷分布、outstanding、cache条件、backpressure、warm-up/計測窓、seed、測定方法を保持。理論帯域と実効帯域、min/max/平均/p95、cyclesと時間を区別。cycle→nsは該当clock domainの周期を用いる。
アーキテクチャモデルの結果はprovenance=modelとして実RTL測定と分離。

## 7. 比較・判定
左: 仕様/制約の該当箇所。右: SDC/UPF/RTL/EDAレポート。数値条件は要求値、測定値、単位、mode/corner、margin、版、証跡へリンク。適用条件が一致しない場合はincomparable/unknownとする。
上限制約のmargin=limit-measured、下限はmeasured-limit。単位・次元の一致、測定精度、丸めを明示。等価性の判定は未検証の文字列比較で行わない。
評価例: Fmax>=800MHzという要求に対し、同一条件の正式測定が750MHzならFAIL、margin=-50MHz。別cornerの900MHzは同じ要求条件に該当するとは限らない。

## 8. adapter contract
各ツールは read-only import で標準化Measurement/Diagnostic/Evidenceへ変換。元レポートの行/表/JSON pathを保持。対応version、未対応項目、抽出警告、元hashを記録。商用EDAの出力形式は実物fixtureで検証し、秘密情報を外部送信しない。ツール実行はユーザーの既存フローで行う。

## 9. 受入
EDA-AT-01: 同一要求の複数cornerを混同せず判定。
EDA-AT-02: mW/W、MHz/Hz、cycle/nsの単位変換とdomain不一致。
EDA-AT-03: SDCの未解決selectorを成功としない。
EDA-AT-04: CDC waiver期限と版変更で再レビュー。
EDA-AT-05: 同一階層のinclusive/exclusive面積を二重計上しない。
EDA-AT-06: 性能モデル、RTL実測、旧版、DEMOを明示区別。

## 評価条件と測定値の比較

`eda_report.py` は scope、mode、corner、domain、conditionsDigest と単位を照合する。
stage と powerState は双方に指定された場合に一致を確認し、片側だけの指定は unknown とする。
既知の条件不一致は incomparable とし、測定値を合否判定に使わない。モデル値は参考情報として区別する。
CSV は従来の列順に加え、末尾に `stage,powerState` を持つ形式を読み込める。
