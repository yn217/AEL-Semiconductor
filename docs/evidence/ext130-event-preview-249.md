# EXT-130 DUT イベント照合

#249 の限定プレビュー。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存の固定座標照合を再利用し、run・scope・binding を固定した提示、
受付、拒否、timeout を区別する。明示依存の順序と提示・受付間の
transactionRef を照合し、同一イベントの再利用と競合を検出する。
driver ログ単独、未確定観測、異 domain 順序は一致としない。

```sh
python -B -m unittest discover -s tests/unit -p test_stimulus_event_preview.py -v
python -B -m unittest discover -s tests/unit -p test_stimulus_conformance.py -v
```

新規4件、既存6件成功。合成固定イベントの対照。実波形 adapter、
可変window、独立受入は未実施。DUT checkpoint は別評価で、刺激一致から
PASS を導かない。共有 UI/API、正式 schema、正本は変更していない。
