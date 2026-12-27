# EXT-102 候補の比較記録

#219 は #100 の採否レビュー待ち。製品実装と MVP 受入には算入しない。
基準は `065ed828`。契約候補は [v0.42](../design-intent-rule-contract.md)。
担当表では [#39](https://github.com/yn217/AEL--Semiconductor/issues/39) に対応する。

既存の `src/sael/analysis/design_rule_check.py` は候補ライブラリであり、
`tests/unit/test_design_rule_check.py` が固定入力で検査する。
条件が偽なら対象外、値が不足すれば unknown、適用時の違反は
`prohibition_violation` と `invariant_violation` に分かれる。
有限観測の合格を全状態の証明として扱わない。今回の変更は固定対照試験と記録に限定した。

構造依存の候補評価は経路と graph 完全性を扱うが、適用条件は評価しない。
直接・推移・FF境界の扱いと条件に必要な型、対象段階を採用時に確認する。
承認候補の照合は判断とルールの digest が中心で、契約が求める profile と
根拠閉包の照合は採用判断時の残件。権限と承認経路も未確定。
候補結果から規範要求や製品の FAIL を自動生成する経路は追加していない。

Windows、Python 3.10 で次を実行した。

```sh
python -B -m unittest discover -s tests/unit -p test_design_rule_check.py
```

13 件合格。固定対照は両カテゴリの正常、違反、条件偽、条件未決を含む。
採否、実装範囲、独立受入は未決。
