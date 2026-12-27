# EXT-149 worktree scope candidate

## 確認済み

Windows、Python 3.10.9、Git 2.37.3.windows.1。固定 fixture は一時リポジトリの空 commit と、同じ common directory を共有する worktree A/B。入力版は fixture の S1/default と、変更対照の S2 または A の追加 commit。要求、索引、出力は各 checkout 内の別パスを指定した。

```powershell
python -m unittest discover -s tests/unit -p test_worktree_scope_candidate.py
python -m unittest discover -s tests/unit -p test_worktree_identity.py
```

候補テストは3件成功。既存 identity テストは10件成功。A/B のパスと永続キャッシュ名前空間が異なること、A の版変更が B を無効化しないこと、逸脱パス・同一パス・未確認 checkout を拒否することを確認した。

## 残件

候補は既存 identity を使うローカルの経路計画と再照合に限定する。実際の要求読取り、索引・出力の書込み経路への接続、OS 権限、検査後の差替え競合、Windows の junction と hardlink、Git 操作の強制隔離は未確認。dirty 内容の版固定には呼出側の snapshot 管理が必要。採否と独立受入は人による確認を要する。
