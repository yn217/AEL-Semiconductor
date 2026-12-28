# 再編後の構成・移行ガイド (DIR-08)

基準SHAは `inventory/dir-migration-ledger.json` の `base_sha`。旧パスから現在のパスは `python tools/dir08_path_map.py show <旧パス>` で引ける。

## 旧新パス対応の正本
| 段階 | 内容 | 記録 |
|---|---|---|
| DIR-01 | 基準時点の全ファイル棚卸し (new_path は候補) | `inventory/dir-migration-ledger.json` |
| DIR-02 | 仕様を機能別に分類。利用ガイド・実行証跡・レビュー記録は `docs/` に維持 | `inventory/dir02-spec-moves.json` |
| DIR-03 | CLI・サーバー・MCP と台帳記載の Python 実装を `src/sael/` の各パッケージへ。旧パスは互換ラッパー。台帳にないルートモジュールは配置を維持 | `inventory/dir03-package-moves.json` |
| DIR-04 | `viewer/*` を `app/components/features/rendering/state/workers/services/styles` へ。旧フラットURLは配信継続 | `viewer_paths.py` の `MOVED` |
| DIR-05 | `schemas/ api/ db/` を `contracts/` へ | `contracts/LEDGER.json` |
| DIR-06 | 参照オラクル等を `tests/reference`、候補シナリオを `tests/contract/candidates` へ。残りのフラットな試験は未移設 | `inventory/dir06-test-moves.json` |
| DIR-06 追補 | AI 出力検査と抽出比較の単体試験を `tests/unit` へ移設 | `inventory/dir06-followup-moves.json` |
| DIR-07 | 新設 `management/` と生成ツール(移設ではない) | `inventory/dir07-management.json` |

DIR-01 台帳の `python-module` の `src/ael/...` と `test-python` の `tests/python/...` は候補のままで、実際の配置とは異なる。実際の配置は上表の記録が正本。`tools/dir08_path_map.py check` が、台帳の全ファイルが旧パスまたは記録された新パスに存在することを検査する。

## 使い方
- 契約内の `docs/NN` 引用は `inventory/dir02-contract-refs.json` で機能別仕様へ対応付ける。`python tools/dir02_contract_refs.py` で照合する。同番号の文書は契約名・操作名の根拠を確認する。契約ファイル本体と DIR-05 のハッシュは維持する。
- [機能別仕様索引](../specifications/INDEX.md) から移設済み仕様を参照する。仕様の変更は `specifications/` で行い、`python tools/dir02_specs.py --sync-legacy` で旧 `docs/` の互換コピーを更新する。`python tools/dir02_specs.py` で内容・リンク・索引を確認する。追加時は台帳を更新して `--import-legacy`、`--write-index` を実行する。未分類の仕様と利用ガイドは `docs/` に残る。
- DIR-06 追補の収集 ID・skip・内容ハッシュを確認する場合は `python -m tools.dir06_followup_check` を実行する。パッケージ探索時の `unit.` 接頭辞は旧モジュール名に正規化して比較する。検査は試験を実行しない。
- 移設した試験だけを実行する場合は `python -m unittest discover -s tests/unit -p test_ai_result_validator.py` と `python -m unittest discover -s tests/unit -p test_extraction_compare.py` を使用する。通常の `tests` 探索でも `unit` パッケージから収集できる。
- 全体回帰: `python tools/regression_suite.py --report regression.json` (`--list` で工程一覧、`--stage ID` で絞込、`--strict` で未実行も失敗扱い)。
- レポートには基準 SHA と HEAD、コミット間の変更、追跡済み作業ツリーの差分を記録する。`--baseline SHA` で基準を指定できる。未追跡ファイルは差分に含まない。移動前後の比較には DIR-01 の基準を指定し、旧新パスは各移設台帳で確認する。
- 例として `python tools/regression_suite.py --stage ledger-path-map --report regression-path-map.json` で対象工程だけを実行する。PR には実行 OS、対象 SHA、実行工程、失敗・未実行理由を添付する。CI の全工程結果は各 OS の成果物で確認する。
- 工程: リンク / import境界 / ビューワー静的import / 起動 / offline CLI / API / MCP / 契約runner / RTLオラクル / ビューワー(node) / ブラウザE2E / 台帳。
- 前提が無い工程 (node 未導入、playwright 未導入など) は `not-run` と理由を報告に残す。合格扱いにしない。

## OS差分
- CI は ubuntu-latest と windows-latest の両方で `.github/workflows/regression.yml` を実行し、OSごとの報告を成果物に保存する。
- ブラウザE2E は `playwright` と `msedge` チャンネルを前提とする。`requirements.txt` に playwright は無いため CI では `not-run` になる。
- 上記以外のOS別の挙動差は未調査。Linux での実行結果はこの環境では得られていない。

## 既知の未解決 (DIR-08 時点)
- `docs/` の28件のリンクが旧パス (`../schemas/` `../api/` `../db/` `../viewer/matrix.js`) を指し、`tools/audit_spec_links.py` が失敗する。docs は仕様正本のため本作業では変更していない。修正方針 (docs側の書換え、または旧パスの互換配置) は判断待ち。
- DIR-02 の完了、ルート直下の残りのPythonモジュールの配置、フラットな試験の移設は未確認・未実施。
