# SV解析の同時実行制御

SVの構文解析と定義ナビゲーションは、プロセス内で最大2件、入力合計64 MiBの
FIFO受付を共有する。選択モジュールの読込も受付後に行う。索引キャッシュの
保持量は別途管理する。この上限は入力バイト数であり、native parserのRSS上限ではない。
待機中の要求の取消しと実環境のピークRSSは未測定。

対象試験 `python -m unittest discover -s tests -p 'test_analysis_budget.py'`。
