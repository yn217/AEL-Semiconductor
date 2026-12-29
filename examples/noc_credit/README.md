# NoC credit / packet lock 評価fixture

`specs/noc_credit.md` を仕様の正本とし、RTL(6ファイル)とsmoke benchを比較用に登録した。
REQ-NOC-001〜007の実装関連、VP-NOC-01〜11のパタンと実現箇所(smoke bench)はレビュー前の候補。
SVA(`verif/noc_credit_sva.sv`)は成果物 ART-SVA-NOC として登録し、REQ-NOC-002/004/005 に
`verified_by` を付け、アンカーは検査しているアサーション行に置いた。SVAの実行はVerilator必須で、
この登録は実行成功を示さない。REQ-NOC-007(進行性)は仮定付きformal/解析が必要で、パタンもSVAも付けていない。
構造検査の版付き証跡は末尾の手順を参照。RTL・SVA の実行成功を示す EvidenceRun は登録していない。

## 独立Oracleと SVA の実行記録(REM-050)

| 項目 | 内容 |
|---|---|
| 版 | 基準 `d6c93334`(作業開始時の HEAD)。この記録のコミットより前の内容が対象。Oracle は `C = 4`, `VCS = 2` の固定値。環境: Windows 10 Home 10.0.19045, Python 3.10.9, Verilator なし |
| SVA | `verif/noc_credit_sva.sv`。パラメータ `C`(既定4)。入力: RTLのポート、`dut.credit` `dut.owner_valid` `dut.owner_src`。出力: アサーション成否 |
| Oracle | `oracles/noc_credit_oracle.py`。入力: トレース1行ごとの pre-edge ポート値。出力: `errors`(oracle違反)、`env_violations`(環境違反)、`accepted`。RTLは読まない |
| トレース | `tests/noc_credit_trace_tb.sv`。期待値を持たず、`TR` 行を出力する。`+define+NOC_SVA` で SVA も同時に組み込む |
| 正常対照 | `control()` の `normal`。不正returnを入れない。PASS には oracle・SVA とも違反0、`accepted > 400` |
| 故障対照 | `FAULTS` の10件。各件で oracle または SVA が違反を検出すると DETECTED |
| 不正return対照 | `+BAD_RETURN=1` と `+define+NOC_ALLOW_INVALID_RETURN` を付け、環境の assume だけ外す。DUTのアサーションは有効のまま |

再現コマンド(リポジトリのルートで実行):

- パーサ・ログ・Oracle の試験(Verilator 不要): `python -m unittest discover -s tests/oracles -p test_noc_credit_oracle.py`
- RTL・SVA・故障対照の試験(Verilator 必須、Linux): `python -m unittest discover -s tests/oracles -p test_noc_credit_rtl_oracle.py`
- smoke bench(Verilator 必須): `python -m unittest discover -s tests/rtl -p test_noc_credit_rtl.py`

ログは `NOC_CREDIT_LOG_DIR` に `normal_control.log` と `fault_control.log` として別々に書く。

### 実行結果

- `test_noc_credit_oracle.py`: 13件 OK(Oracle・トレース解析の正常・異常試験を含む)。
- `test_noc_credit_rtl_oracle.py`: 10件中 5件 OK、5件 skip(Verilator 不在)。RTL・SVA を伴う試験は未実行。
- `test_noc_credit_rtl.py`: Verilator 不在のため未実行(skip 扱い)。
- SVA のコンパイル・実行、正常対照・故障対照の RTL 実行、進行性の formal: 未達(この環境に Verilator・yosys・sby が無い)。
- Verilator 5.020 と 5.052 の Linux 実行は確認していない(CI の実行結果も未確認)。

## 未対応範囲

- REQ-NOC-007(進行性): 仮定付きの formal または解析が未作成。仮定の選定は仕様判断が必要なため、このfixtureでは実装していない。
- RTL・SVA の実行証跡は未登録。上記の未実行の結果を成功として登録しない。
- Windows での RTL 実行は行っていない。

## 補足

- `verif/noc_credit_sva.sv` のヘッダにある `tests/test_ip_sva_rtl.py` は存在しない。SVA を実行するのは `tests/oracles/test_noc_credit_rtl_oracle.py` である。
- 環境仮定の `m_return_not_full*` は、`NOC_ALLOW_INVALID_RETURN` を定義した不正return対照でだけ外れる。正常対照では不正returnを注入しない。

Workbenchには `python sael.py --project examples/noc_credit serve` で接続する。
原文を変更した場合はハッシュと範囲を再確認する。`create_draft_records.py` は名前付きdraftを上書きするため、
手動レビュー済みの編集を保護した上で意図的に再生成するときだけ実行する。

## Workbench の版付き構造検査証跡

基準 `47c48238`、Windows 10.0.19045、Python 3.10.9 で FX-07/08 のリンク範囲を検査した。
`verif/structural-inspection.log` は実際の検査結果で、`EV-NOC-STRUCTURAL-01` が入力ダイジェストと結び付ける。
構造チェックの成功はシミュレーションや SVA の成功を示さない。該当する 6 パタンの実行判定はすべて判定不能とする。
REQ-NOC-007 の進行性は環境仮定の合意待ちであり、証跡によって充足としない。

`python -B tests/browser_noc_credit_trace.py` で Edge の要求・RTL・SVA・パタン・証跡への移動を確認する。
検査を再生成する場合は `python -B -m sael.verification.noc_credit_workbench --project examples/noc_credit` で
JSON を標準出力に得る。新しいログを登録した後、`evidence noc-manifest` にログ ID、実際の開始・終了時刻、
新しい run ID と出力先を指定し、通常の `evidence import` で取り込む。入力変更後の旧版は現行証跡に計上しない。
