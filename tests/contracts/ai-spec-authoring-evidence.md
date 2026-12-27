# AI仕様ドラフト作成・独立レビュー 証跡（REM-041 / #85）

## 対象
- 対象版: `ai_spec_authoring.py` の `TEMPLATE_VERSION = 79-7.2-v0.20`、仕様 `docs/79-ai-spec-authoring.md`
- 対象範囲: 章計画の完了判定、中断再開、根拠 ref/digest 検査、章適用判定、ID再生成、章間の幅整合、原文差分の承認
- 状態: REM-041 は open のまま（独立受入ではない）

## 入出力
- `inventory_status(units)`: 入力 SourceUnit 一覧（id/kind/fetched）→ `{complete, pending}`
- `plan_completion(plan, chapter_results)`: 計画と9章の状態 → `{complete, states}`（全章 approved かつ計画が妥当な場合のみ complete）
- `resume_run(state, interrupted_after)`: 対象・完了・未完了 → 再開状態。対象が失われていれば ValueError
- `check_evidence(candidate, source_index)`: 候補の sourceRefs / sourceDigests → エラー一覧
- `chapter_applicability(plan)`: 9章の `{applicable, reason}`。判定の無い章は applicable=True（スキップさせない既定）
- `regenerate_ids(source_units, existing_candidates)`: 既存 sourceUnitId→候補ID を保持し、新規は未使用の `CAND-nnn`
- `check_interface_widths(chapter_drafts)`: 同名信号の章間幅不一致の診断
- `apply_source_diff(diff, approvals)`: 設計者の承認がある差分のみ `applied=True`（sidecar 範囲。原文は編集しない）

## 再現コマンドと結果
```
python -m unittest discover -s tests -p test_ai_spec_authoring_acceptance.py
  Ran 23 tests ... OK (expected failures=1)
python -m unittest discover -s tests -p test_ai_spec_authoring_model.py
  Ran 9 tests ... OK
python -m unittest discover -s tests -p test_ai_spec_authoring.py
  Ran 17 tests ... OK
```

## 未対応範囲・未達
- expectedFailure 1件: `test_unfetched_table_blocks_completion`。`plan_completion` は棚卸し結果を引数で受けないため、未取得の表があっても章が全承認なら complete になる。仕様上の接続方法（棚卸しを完了判定へどう渡すか）は仕様判断待ち。
- 全 SourceUnit の棚卸し、AI による実仕様ドラフト生成、独立レビューは未実施。
- 章適用判定の既定値（判定無し=適用）は仕様未確定のため暫定。
- 原文の実ファイル編集は MVP 対象外（67）のため行わない。
- 実ブラウザ確認、別OS確認、外部ツールは未実施。

## 記録（#34 不足分の確認時点）
- 対象コミット: `42256887`（gap2/a）。作業ツリーは確認時点で clean
- 環境: Windows 10 Home 10.0.19045、Python 3.10.9（pytest 未導入）
- 再現コマンドと結果:
```
python -m unittest discover -s tests/acceptance -p test_ai_spec_authoring_acceptance.py
  Ran 23 tests ... OK (expected failures=1)
python -m unittest discover -s tests -p test_ai_generation_queue.py
  Ran 7 tests ... OK
python -m unittest discover -s tests -p test_provider*.py
  Ran 36 tests ... OK
```
- REM-041 の未達: 棚卸しの完了判定への接続、仕様レビュー検出、製品経路（仕様判断待ち）
- REM-042 の未達: 検証生成キューの製品経路接続、実プロセス停止を含む復旧試験
- REM-043 の未達: 製品内の同値/包含・独立反証・統合の実行経路と結合試験
- REM-044 の状態: 呼出回数上限（`SAEL_MAX_TASK_REQUESTS`）と出力トークン上限（`SAEL_MAX_TASK_OUTPUT_TOKENS`）は実装済み。金額予算は単価・使用量の取得方法が未決のため未達
- REM-045 の未達: AI評価セット、誤報/漏れ測定
- EXP-AT-02 の未達: 実ブラウザ確認、独立レビュー、別OS確認
