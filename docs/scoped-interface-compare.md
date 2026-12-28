# 両 IP の契約候補比較

IP 別抽出観点から「両IPの契約候補を比較」を開き、プロジェクト内の JSON を二つ指定する。各ファイルは読み取り専用で、例えば次の形を取る。

```json
{
  "identity": {"snapshotId": "S1", "profileId": "producer", "instanceId": "top.tx", "domain": "clk_tx"},
  "endpoint": {"id": "tx.data", "direction": "out", "width": 8}
}
```

Consumer 側も同じ形式で指定する。幅、方向、bit 対応、domain、reset 等の既存契約検査を表示する。未記載の項目や異なる版・プロファイルは判定不能になり得る。識別子は文書の申告値で、原本との照合や承認は別途必要となる。結果には両文書の SHA-256 を含める。ファイルはプロジェクト内に限定し、各 1 MiB を上限とする。
