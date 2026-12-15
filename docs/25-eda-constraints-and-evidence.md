# 25 設計制約・EDA結果トレーサビリティ仕様 v0.5

後続拡張（M5中心）。MVPのRTL・仕様・検証パタン左右比較を優先する。SDC/UPF/STA/CDC/物理設計を再実装せず、仕様上の要求値と既存EDA成果物の対応を管理する。本書のフィールドは拡張案でありschema v1にそのまま追加しない。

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
