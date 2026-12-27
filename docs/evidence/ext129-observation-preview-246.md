# EXT-129 checker 観測対応

#246 の固定 FIFO 対照。Windows / Python 3.10.9、基準 HEAD `07e4c94b`。
既存 `checker_assessment.assess` に先立ち、仕様と checker の宣言済み観測点の
signal、bit範囲、phase、clock、instance を照合する専用 preview を追加した。
版・reset・enable・bound・oracle/checker digest の不一致は未判定。
宣言一致後も既存 oracle と正常・異常対照で評価する。

```sh
python -B -m unittest discover -s tests/unit -p test_checker_observation_preview.py -v
python -B -m unittest discover -s tests/unit -p test_checker_assessment.py -v
```

新規4件、既存18件成功。誤bit、phase、報告cycle、古いdigest、reset欠落を確認。
観測リンクが一致していても、低位bitを無視するcheckerや報告が遅れるcheckerは
異常対照で false_negative となる。宣言の一致は実 checker の配線証明を意味しない。
実SVA/UVM、RTL mutation、独立oracle審査、非有界同値性、独立受入は未実施。
共有UI/API、正式schema、正本は変更していない。
