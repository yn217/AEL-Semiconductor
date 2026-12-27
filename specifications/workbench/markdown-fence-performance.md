# Markdown 原文のランダム表示

未読の行へ移動するとき、256行単位の索引を使い、最大1 MiBのブロックからフェンス候補を探します。候補のないブロックでは行ごとの読み出しを省きます。大きなブロックは行単位処理へ戻します。

`python tests/markdown_fence_scale.py` は100万行の合成文書で、索引作成を除いた初回フェンス判定を3回比較します。Windows / Python 3.10 の測定値は行走査 1158.40、1084.96、1249.00 ms、ブロック走査 202.95、191.54、155.85 ms でした。OSキャッシュを含む局所計測です。ブラウザ描画時間は測定していません。

`python -m unittest discover -s tests -p test_markdown_fence_blocks.py` で CRLF、ランダムなフェンス、長行の結果を独立した行走査と照合します。

Markdown と SystemVerilog の状態チェックポイントは行番号順に保持し、直前の位置を二分探索します。`python tests/lex_checkpoint_scale.py` は約1億行相当の390,625チェックポイントを使います。Windows / Python 3.10 の30回の中央値は全件走査 42.97 ms、二分探索 0.007 ms でした。索引構築とファイル読み出しは計測対象外です。
# 同時読み取り

同じ原文の遠距離の構文状態を複数ペインが要求した場合、Markdown と RTL の
初回走査をそれぞれ直列化し、後続要求は保存済みチェックポイントを利用します。
近距離の読み取りは走査ロックを待ちません。原文の版確認は各要求で行います。
`tests/test_sv_lex_context.py` と `tests/test_markdown_fence_blocks.py` で
同時要求時のチェックポイント再利用を確認します。
