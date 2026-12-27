# L01 幅別インスタンスの確認

対象は REM-032、AT-029、ELAB-D01、ELAB-D10。基準は `8e7ec23e937ccbce1bed7551d4c9e5e0ce44c549`。既存の pyslang 11.0.0 を使用した。

`examples/analysis_fixture/rtl/width_instances.sv` を一時プロジェクトの `rtl/top.sv` にコピーし、空の仕様文書を添えて `python sael.py init --root <project> --spec specs/top.md --rtl rtl/top.sv --top top --no-requirements` で初期化した。

Windows 10 と WSL2 Linux でそれぞれ `python -B elaboration.py --project <project>` を実行し、標準出力を UTF-8 の `windows.json` と `linux.json` に保存した。両結果を `python -B tests/compare_elaboration_runs.py windows.json linux.json --width-fixture` で比較した。

両環境とも `elaborated`。`top.u8` と `top.u16` は同じ `width_leaf` 定義を参照し、WIDTH と a/y の解決幅はそれぞれ 8、16。正規化結果の SHA-256 は双方 `c33beee1a715cd36c74a31943b0a59649a88da11247ddd9329dcae10684eda5f`。入力 digest と parser 版も一致した。

Windows の `python -B tests/browser_elaboration_instances.py` でも実ブラウザの階層表示を確認した。Linux は WSL2 で確認した。独立レビューと他の Linux ディストリビューションでの確認は未実施。
