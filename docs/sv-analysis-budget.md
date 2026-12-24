# SV解析の同時実行制御

SVの構文解析と定義ナビゲーションは、プロセス内で最大2件、入力合計64 MiBの
FIFO受付を共有する。選択モジュールの読込も受付後に行う。索引キャッシュの
保持量は別途管理する。この上限は入力バイト数であり、native parserのRSS上限ではない。
索引ジョブから渡された取消しは待機中にも確認する。実行中のnative parserは
途中停止できないため、解析終了後に取消しを確認して結果を破棄する。
実環境のピークRSSは未測定。

対象試験 `python -m unittest discover -s tests -p 'test_analysis_budget.py'`。
# RTL 候補検索の読み飛ばし

各文脈範囲で候補数または調査数の上限に達した場合、次の範囲までの
不要な読み取りを省く。直前の1バイトを保持し、識別子境界を検査する。
最終範囲の上限到達後は走査を終了する。原文の版確認は継続する。
対象試験は `python -m unittest discover -s tests -p test_large_rtl_routing.py`。
