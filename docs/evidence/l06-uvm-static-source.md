# L06 静的 UVM の原文確認

REM-038。基準 `d50e1e9b`。Windows 10、Python 3.10、既存の pyslang 11.0.0、Edge のヘッドレス実行で確認した。

独立した bus fixture の class、sequence 派生 class、covergroup、coverpoint の所属とラベルを原文行と照合した。coverpoint の所属 covergroup とラベルを索引に保持し、Workbench に表示する。マクロは未展開であり、静的構文から実行時の階層・接続・coverage を認定しない。

`python -B -m unittest discover -s tests/unit -p test_uvm_adapter.py` は 4 件成功。`python -B tests/browser_uvm_static_source.py` は成功。ブラウザでは class、covergroup、マクロの原文移動と該当範囲の表示を確認した。

UVM シミュレーション実行と独立承認は未実施。
