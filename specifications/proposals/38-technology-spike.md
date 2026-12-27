# DEV-001 技術スパイクの記録

## 2026-12-26 の限定再確認

[Windows](../../evidence/core/dev001-windows-20261226.json) と
[WSL2 Linux](../../evidence/core/dev001-linux-20261226.json) で
`python -B tools/technology_spike.py --report <report.json>` を実行した。
loopback、root 配信、ポート競合、再起動、ポート解放と位置試験6件が成功した。
両報告のコード・fixtureハッシュと依存版は比較スクリプトで一致した。
Linux は隔離した追加依存ディレクトリから pypdf 6.9.2 を読み込んだ。
GitHub Actions は請求設定の注記により runner 未起動だったため、ローカル実行を記録した。
Monaco 比較、配布物全体のライセンス審査、独立承認は未実施。

## 現行実装の選択

- Core は Python 3.10 と標準ライブラリの HTTP サーバーを使う。専用の GUI や追加の Web フレームワークは必須にしない。
- Web UI は同一オリジンの静的 ES Modules と Core API で構成する。Markdown と原文位置は専用レンダラーで扱う。Monaco は現行実装に含まれず、比較評価は未実施。
- SystemVerilog の構文解析は pyslang 11.0.0 を使う。インストール済みパッケージのライセンス分類は MIT。大容量時は設計単位を走査して必要な単位を解析する。未対応構文は解析制限として扱う。

## 確認結果

### 再実行手順

`python -B tools/technology_spike.py --report .sael-cache/technology-spike.json`

隔離した FIFO コピーで loopback 起動、占有ポート拒否、再起動後の snapshot 一致を確認する。SV・位置情報の限定試験を実行し、OS、Python、SQLite、依存版とライセンス分類、fixture digest、終了コード、試験出力を JSON に記録する。失敗時は終了コード 1 を返す。Windows と Linux でそれぞれ実行する。レポートは生成物のため既定ではコミットしない。

### 2026-12-21 Windows 限定再確認

[Windows 実行記録](../../evidence/core/dev001-windows-focused.json)は Windows 10 / Python 3.10.9 / SQLite 3.39.4。[Linux 実行記録](../../evidence/core/dev001-linux-focused.json)は WSL2 / Python 3.10.22 / SQLite 3.53.1。両環境で loopback、占有ポート拒否、再起動時の snapshot 一致と、SV・Unicode・CRLF の選択した位置試験6件が成功した。fixture SHA は一致し、Linux は固定依存を隔離環境に導入した。配布全体のライセンス審査と独立レビューは未実施。

実装・fixture・依存版・試験項目の一致は次で確認する。実装変更後は両OSでスパイクを再実行する。照合成功は独立承認を付与しない。

```sh
python -B tools/compare_technology_spikes.py evidence/core/dev001-windows-focused.json evidence/core/dev001-linux-focused.json
```

2026-12-18 の再確認結果を示す。

|環境|結果|
|---|---|
|Windows 10 / Python 3.10.9 / SQLite 3.39.4|起動・競合・再起動 3 項目、SV 9 件、単位ストリーム 12 件、位置情報 2 件成功|
|WSL2 Linux / Python 3.10.22 / SQLite 3.53.1|同じ 3 項目と 23 件成功|

両環境の fixture SHA-256 は `62e4c95089a16ed999523fe665aa84cd6912979c2776fa790b5090493af1e8db`。Windows のリスナーは排他的に bind する。試験用 Model の初期化漏れも修正した。Monaco 比較、配布物全体のライセンス審査、独立レビューは未実施。

### 既存の確認記録

Windows 10 / Python 3.10.9 と WSL Ubuntu / Python 3.10.22 で次を確認した。

- `python -B -m unittest discover -s tests -p test_sv_adapter.py` は各9件成功。
- `python -B -m unittest discover -s tests -p test_sv_unit_stream.py` は各7件成功。
- `python -B -m unittest discover -s tests -p test_source_range.py` は各2件成功。
- FIFO のローカルサーバーで `/api/snapshot` は両環境とも HTTP 200、同一 snapshot ID を返した。Linux は既存 wheelhouse から隔離した仮想環境へ pyslang、jsonschema、PyYAML をオフライン導入した。

ブラウザの描画・操作、Monaco の位置変換、実 SoC の解析精度はこの確認に含まない。配布ライセンス全体の確認と独立した受入レビューも未完了。

### Monaco 位置情報の比較

`tools/spikes/monaco` に隔離した再現用スパイクを置く。実行手順は同ディレクトリの `README.md` を参照。Monaco 0.52.2 のパッケージは MIT と宣言されている。固定版と integrity は lockfile で確認する。

Windows 10 / Edge 159 で、日本語・絵文字・CRLF、排他的範囲、offset 往復、読み取り専用表示と装飾、現行の `textSlice` との位置一致を確認した。10,000 行の plaintext モデル生成は一回の測定で約 27 ms。外部リクエストは 0 件。描画完了時間や製品全体の性能を示す数値ではない。

現行 UI はサーバーから必要範囲を取得する方式を維持する。Monaco の採用判断には、実際の言語トークン化、分割ペイン、長大ファイルの描画・メモリ比較と Linux ブラウザでの再測定が残る。配布ライセンス全体の審査と独立レビューも未完了。

追加の `--render` 測定では Windows / Edge の SystemVerilog 読み取り専用エディタで各 3 回測定した。再実行時の 10,000 行の初期表示中央値は 75.5 ms、100,000 行では 244.7 ms。各回の DOM 表示行は 23 行だった。初期表示にはモデル生成と二回の animation frame を含む。

現行 UI の `compare_viewer.py` では同じ生成代入文を使い、Windows / Edge で各 3 回、10,000 行の先頭生成行への移動中央値 91.5 ms、末尾 78.2 ms。100,000 行では 91.4 ms、78.7 ms。DOM は 59 行だった。索引・初期ページ読込を除外し、対象行が 3 frame 連続で表示されるまでを測定した。

Monaco の生成済みモデルでの先頭・末尾移動中央値は 10,000 行で 54.3 ms、54.2 ms、100,000 行で 123.9 ms、246.7 ms。両方式で表示領域と初期化条件が異なり、試行間の変動も大きいため速度比は算出しない。

追加の Chromium CDP 測定では GC 後のページ JavaScript ヒープ増分は Monaco が 10,000 行で 1,884,064 bytes、100,000 行で 5,480,332 bytes。現行 UI はそれぞれ 718,156 bytes、714,128 bytes だった。各 1 回の参考値で、Monaco は全モデル保持、現行 UI は必要な窓のみ保持する。DOM 関連ヒープ、backing storage は JSON の別項目に記録し、worker、Core、ブラウザ全体のメモリは含まない。Linux ブラウザ測定は未実施。

## 本家 AEL との関係

[AEL 公式サイト](https://ael.sh/)は、設計意図・構造・振る舞い・判断を型付きの KCL 宣言で表し、実装を `impl.Bind` で結び、`ael.lock` と `ael check` で変更を検出する構成を紹介している。SAEL MVP はこの考え方を半導体向けに採用する。JSON/YAML の契約を使うため、本家の `.k`、CLI、lock 形式の互換性は保証しない。

|本家の概念|SAEL での対応と制限|
|---|---|
|Requirement / Component|Requirement / Component。半導体の端子・clock・reset・parameter は Component 拡張で記述する。|
|Invariant / Operation / Config|MVP では要求・条件・検証義務と profile に分けて記録する。独立した完全な式評価器は未実装。|
|impl.Bind|Artifact・Anchor・Trace に分け、範囲と内容版を検査する。リンク候補は Review と区別する。|
|検証への結合|VerificationObligation・VerificationPattern・EvidenceRun を区別する。実行結果は版と profile を照合する。|
|変更検出|snapshot と内容 hash で版を固定する。本家の `ael.lock` は生成しない。|

本家 KCL との相互変換を追加する場合は、型・参照・版の対応とライセンスを別途検証する。MVP の正規契約は docs/19 と schemas に従う。

### 階層解析時の include 収集

階層解析の入力収集ではコメント、文字列、エスケープ識別子中の `include 表記を除外する。実際の include はリテラル相対パスに限定し、登録済みプロファイルのファイルを検証する。条件付き include は依存候補として保守的に収集する。`tests/test_elaboration.py` に字句判別と範囲外パス拒否の試験がある。
