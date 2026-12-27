# #331 Arbitration 解析規則

仕様根拠は docs/43 §9.2、基準は `main@89f94d3`、作業時 HEAD は
`f56b19ab9816b19879066db71ffea3185e0a49bc`。

既存 `sael.core.arbitration_contract` の eligibility、RR、grant、pointer、
stall、lock、公平性の判定を再利用した。専用の
`sael.core.arbitration_cycle_review.review_cycle` は明示した候補規則と観測を
一周期単位で照合し、選択・pointer の差分と根拠 anchor を返す。別版/profile の
観測は stale とし、未定義の優先規則や wrap を補完しない。lock の終了や所有者消滅時の
次選択は引継ぎ規則を推測せず未判定とする。

公平性は既存の `fairness_verdict` / `judge_fairness` で仮定と観測を分離する。
有限履歴は無限飢餓の不存在を証明しない。新規処理は候補であり、正式契約、
API、Viewer の変更はない。

Windows、Python 3.10.9。
`python -m unittest discover -s tests/unit -p test_arbitration_cycle_review_331.py -v`
は 6 件成功。
`python -m unittest discover -s tests/unit -p test_arbitration_contract.py -q`
は 30 件成功。全体試験は未実行。独立レビュー前の候補。
