# EXT-106 直接 IP 境界比較

## 対象

#222、#100 の採用方針に基づく限定実装。既存の
`interface_contract.evaluate_binding` と `compatibility` を利用する
read-only Core preview を追加した。入力は binding、endpoint、明示された
保証・仮定節、任意の有限 solver context。逆方向は別 binding を指定する。
原文 anchor、instance、snapshot/profile、節の承認状態を確認する。
構造、handshake、符号、byte順、protocol、reset/domain の不足は unknown。
有限式の照合では保証と仮定の非空性を確認し、反例と探索範囲を保持する。

## 確認

```sh
python -B -m unittest discover -s tests/unit -p test_ip_cross_consistency.py -v
python -B -m unittest discover -s tests/unit -p test_ip_cross_consistency_candidate.py -v
```

新規 5 件、既存候補 3 件が成功。直接接続、逆方向、矛盾、欠落、
異なる構成、未承認節、空の保証領域を確認した。

## 制限

adapter/CDC 変換、時間的 trace 包含、共有資源や全体系の進行証明、
RTL 適合性、実 EDA、性能、GUI/API 接続は未実施。
有限式の結果は指定範囲内に限定される。正式 schema/API/DDL と正本は変更しない。
preview は承認や検証実行の証跡を作成しない。
