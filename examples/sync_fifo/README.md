# 同期FIFO 評価用ドラフト fixture

`verif/fifo_verilator.cpp` は実行可能な Verilator 用 scoreboard。各パタンの checkpoint から対応する検査式へのリンクは draft として登録済み。タイミングと意味のレビューは未承認で、この fixture 自体に実行結果は含まない。実行と証跡の生成は [FIFO シミュレーション](../../docs/36-fifo-simulation.md) を参照。

仕様正本: specs/fifo.md。RTL/SVAは比較画面・解析アダプター評価用の参照コードであり、製品RTLではない。12パタン、32 checkpoint、8親要求（Full要求を3 leafに分解）をschema v1の個別JSONとして登録。パタンは刺激の記述仕様で、実行には scoreboard を使用する。元 fixture に承認済み Review と実行証跡は含まない。

関連付けは実ファイル内の文字範囲を用いたrangeアンカー。SHA-256は原ファイルと選択文字列から計算し、行列は1-based Unicode code point・末尾exclusive。自動解析による再解決と schema 検査を利用できる。独立goldレビューは未実施。SVAのリンクはラベルへの候補で、assertion全体の検証力を保証しない。scoreboard の刺激と検査式へのリンクもレビュー対象とする。

Workbenchはこれらの実データを表示し、候補/未承認/未実施を区別すること。人工PASSを登録しない。次の作業はschema検査、ASTへの再アンカー、独立oracle、テストベンチ実装、実行証跡の記録。
