# L21 DFT・RAS の適用性と故障記録

REM-052 の候補解析を対象とする。基準 `da876fc8`。Windows 10、Python 3.10、Node.js で確認した。正式 schema/API の変更や正本への書込みは行っていない。

DFT の対象外は理由と原文参照がある場合だけ採用する。外部報告の FAIL、明示された未実行、報告未取得を区別する。RAS は保証範囲による適用性と観測記録を別表示し、別版の観測は判定に使わない。保証範囲外を対象外や検出成功に変換しない。

`python -B -m unittest discover -s tests/unit -p test_dft_contract.py` は 24 件、`test_ras_contract.py` は 23 件成功。`python -B -m unittest discover -s tests/unit -p test_dft_contract_api.py` は実 HTTP を含む 6 件成功。`node --test tests/dft-contract.test.mjs tests/ras_contract.test.mjs` で表示モデルを確認した。

実際の ATPG、MBIST、RAS 故障注入は未実施。期待と記録の試験には隔離した仮 fixture を使用した。独立承認は未実施。
