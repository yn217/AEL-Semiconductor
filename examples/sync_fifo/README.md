# 同期FIFO 評価用ドラフト fixture

仕様正本: specs/fifo.md。RTL/SVAは比較画面・解析アダプター評価用の参照コードであり、製品RTLではない。12パタン、32 checkpoint/義務、8親要求（Full要求を3 leafに分解）をschema v1の個別JSONとして登録。すべてdraft、承認済みReviewなし、実行証跡なし。パタンの刺激は記述仕様であり実行可能テストベンチではない。

関連付けは実ファイル内の一意な文字範囲を用いた弱いrangeアンカー。SHA-256は原ファイルと選択文字列から計算し、行列は1-based Unicode code point・末尾exclusive。SV ASTによる再解決、正式なschema validation、コンパイル/シミュレーション、独立goldレビューは未実施。SVAのリンクはラベルへの候補で、assertion全体の検証力を保証しない。条件や期待が複数edgeにわたるパタンは実行テスト化時にstepへ分解する。

Workbenchはこれらの実データを表示し、候補/未承認/未実施を区別すること。人工PASSを登録しない。次の作業はschema検査、ASTへの再アンカー、独立oracle、テストベンチ実装、実行証跡の記録。
