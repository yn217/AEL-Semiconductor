# DEV-001 技術スパイクの記録

## 現行実装の選択

- Core は Python 3.10 と標準ライブラリの HTTP サーバーを使う。専用の GUI や追加の Web フレームワークは必須にしない。
- Web UI は同一オリジンの静的 ES Modules と Core API で構成する。Markdown と原文位置は専用レンダラーで扱う。Monaco は現行実装に含まれず、比較評価は未実施。
- SystemVerilog の構文解析は pyslang 11.0.0 を使う。インストール済みパッケージのライセンス分類は MIT。大容量時は設計単位を走査して必要な単位を解析する。未対応構文は解析制限として扱う。

## 確認結果

### 再実行手順

`python -B tools/technology_spike.py --report .sael-cache/technology-spike.json`

隔離した FIFO コピーで loopback 起動、占有ポート拒否、再起動後の snapshot 一致を確認する。SV・位置情報の限定試験を実行し、OS、Python、SQLite、依存版とライセンス分類、fixture digest、終了コード、試験出力を JSON に記録する。失敗時は終了コード 1 を返す。Windows と Linux でそれぞれ実行する。レポートは生成物のため既定ではコミットしない。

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
