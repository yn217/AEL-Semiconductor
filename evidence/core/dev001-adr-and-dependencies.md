# DEV-001 採否記録（ADR）と依存・ライセンス確認

状態: **提案（独立レビュー未実施）**。docs/38 の記録に基づく。承認を意味しない。

## ADR-001 技術選択

|項目|判断|理由|残る条件|
|---|---|---|---|
|Core / HTTP|採用: Python 3.10+ と標準ライブラリ HTTP サーバー（loopback、同一 origin）|追加の Web フレームワーク不要。起動・占有ポート拒否・再起動後 snapshot 一致を Windows/WSL2 で確認（docs/38）|CI（`technology-spike.yml`）での両OS再現は未実行|
|SV 解析|採用: pyslang 11.0.0|位置情報付き AST の限定試験6件が成功。分類は MIT|実 SoC 規模の精度は未確認。未対応構文は解析制限として扱う|
|Markdown / 原文位置|採用: 専用レンダラー + 現行 `textSlice`|Unicode・CRLF・排他的範囲の位置試験が成功|—|
|Monaco 0.52.2|**保留（不採用確定ではない）**|位置往復は現行と一致。ヒープは全モデル保持のため現行より大きい（10,000行で約1.9MB 対 0.7MB、各1回の参考値）|言語トークン化、分割ペイン、長大ファイル、Linux ブラウザ再測定が未実施|

## 依存とライセンス（`requirements.txt` 固定、実行記録より）

|パッケージ|版|ライセンス分類|
|---|---|---|
|pyslang|11.0.0|MIT（classifier）|
|jsonschema|4.26.0|MIT（License-Expression）|
|PyYAML|6.0.3|MIT（classifier）|
|pypdf|6.9.2|BSD-3-Clause（License-Expression）|
|Monaco（スパイク限定）|0.52.2|MIT（パッケージ宣言）|

出典は `evidence/core/dev001-*-focused.json` と `tools/technology_spike.py` のメタデータ読取り。パッケージの宣言値であり、配布物に含まれる推移的依存・同梱バイナリ・wheel 内ライセンス全文の審査は未実施。

## 未達（本記録で満たさないもの）

- 両OSのCI証跡（ワークフロー追加のみ。GitHub Actions 未実行）
- 配布物全体のライセンス審査
- Monaco 比較の残項目、Linux ブラウザ測定
- 独立レビュー（ADR・依存確認とも）
