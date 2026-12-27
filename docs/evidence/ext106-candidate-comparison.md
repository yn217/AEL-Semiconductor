# EXT-106 候補比較

#222 は #101 の採否レビュー待ち。MVP 受入には算入しない。
基準は `02498132`。契約候補は [v0.89](../ip-cross-consistency-contract.md)。
担当表では [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) と比較する。

既存の `interface_contract.evaluate_binding` は方向・幅・reset の検査と両端の
原文情報を返す。今回のテスト専用候補は同じ検査を利用し、端点の重複・未解決、
異なる snapshot/profile、原文不足、未対応 adapter を unknown として分離する。
固定入力で直接接続の正常例と三項目の矛盾、未知の相手、異なる構成を対照した。
RTL 接続不一致や検証不足の判定、時間的契約、変換、全体の互換証明は対象外。
原文と anchor は入力 fixture の値を保持し、実プロジェクトへのリンクは作らない。

Windows、Python 3.10.9 で次を実行した。

```sh
python -B -m unittest discover -s tests/unit -p test_ip_cross_consistency_candidate.py
```

3 件合格。製品コード、正本、API は変更していない。
対象段階、契約型、承認権限と既存 #39 への統合範囲は #101 での判断待ち。
独立レビューと製品受入は未実施。
