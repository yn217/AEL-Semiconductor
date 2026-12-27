# L13 検証項目の重複統合と反証

REM-043 の候補実行を対象とする。基準 `98680ef8`。正式 schema/API は変更せず、正本への書込みも行わない。

Windows 10、Python 3.10、Node.js で次を実行した。

- `python -B -m unittest discover -s tests/integration -p test_pattern_reduction_independent.py` は 4 件成功。候補実行の保存・読込みを通じて、同値、包含、期待不一致、独立反例、未判定、版不一致、元の根拠保持を確認した。
- `python -B -m unittest discover -s tests/unit -p 'test_pattern_reduction*.py'` は 50 件成功。
- `node tests/contracts/check_pattern_reduction.mjs` は参照 5 件成功。

比較結果は義務対応の集合関係とパタン署名の比較を区別する。削減候補に元義務と根拠を残し、既知の checkpoint 不一致や反証未判定がある場合は承認可能にしない。外部 solver、独立した実行証跡、独立承認は未実施。
