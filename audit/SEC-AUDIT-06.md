# SEC-AUDIT-06 照合結果 (SEC-021〜024)

## 追加実装の参照

| 対象 | 関連変更 |
|---|---|
| SEC-021 | 4ff6521e domain検証とpairwise上限 |
| SEC-022 | 0c9e4fdb 時系列順序と観点義務の保持 |
| SEC-023 | 66062ada 型付きwitnessと探索証拠検証 |
| SEC-024 | db92183b 証拠変更と探索未完了時の判断制御 |

独立した受入判定は未実施。

対象: イシュー #639。方法は静的読解のみです。**コードの実行、テスト実行、再現確認はすべて未実行**です。Bash が拒否されたため、Python による実行確認もしていません。

## 0. イシュー記載との相違
- 行数がイシュー記載と異なります。実測は decision_table.py 184行(記載145)、interaction_cases.py 172行(記載74)、interaction_preview.py 346行(記載112)、boolean_trace_check.py 209行(記載150)、gap_review.py 100行(記載99)です。
- 調査後にファイルが増えた可能性があります。以下の行番号は現在のファイルのものです。
- SAT/SMT/BMC/pairwise の実装を `*.py` で grep しましたが、該当する実装はありませんでした。`address_space.py:76` は無関係です。

## SEC-021 条件組合せ
| 項目 | 結果 | 根拠 |
|---|---|---|
| 直積を全件展開せず ordinal で遅延列挙 | 確認 | decision_table.py:78-79, 117-122 |
| 128桁上限 | 確認 | decision_table.py:80 |
| 1ページ最大100行、filter 検証 | 確認 | decision_table.py:149-155 |
| 最も選択的な軸での rule index | 確認 | decision_table.py:98-105, 107-114 |
| verified のみ確定候補 | 確認 | decision_table.py:132-133 |
| 未承認のみは needs_review | 確認 | decision_table.py:134-135 |
| 候補なしは unknown | 確認 | decision_table.py:36-37 |
| priority 全候補あり、かつ唯一最高なら選択 | 確認 | decision_table.py:41-47 |
| 同順位または priority 欠落なら literal は conflict、他は needs_review | 確認 | decision_table.py:48-50 |
| 承認済みと未承認の混在 | 確認 | defined でも unverifiedRuleIds が残ります (decision_table.py:138)。完了判定の機構は無く、呼出側任せです。 |
| applicability/reachability/stimulusLegality は常に unknown | 確認 | decision_table.py:140-141 |
| constraintsEvaluated=False、obligation/trace/evidence は空 | 確認 | decision_table.py:139, 181, 184 |
| search/gaps_only の走査は1000行で打切り、next で再開 | 確認 | decision_table.py:159-161, 178-181。frontier の持ち方は cursor のみで、「未走査」の義務管理はありません。 |

未実装(追加が必要なもの):
- 型付き軸の抽出と partition の完全性/重複検査。`_unique` は ID 重複のみを見ます (decision_table.py:10-17)。
- 境界値、pairwise、t-wise、資源競合などの生成方式と、生成方式別の期待集合。
- output 別の仕様定義度と到達性。
- symbolic partition。
- 判定: PARTIAL。

## SEC-022 動作シーケンス
- **イシューの指摘(overlap の実関係を検証しない)は現行コードでは当たりません。**
  - overlap は `max(開始) > min(終了)` で拒否します (interaction_cases.py:83-84)。
  - 例 A=[0,1]、B=[3,4] は max=3 > min=1 となり ValueError になる見込みです。ただし実行確認は未実行です。
- **実際の穴は during / interrupted_by です。**
  - interaction_cases.py:81 は「第2の開始が第1の区間内」だけを検査します。
  - 第2の終了 (`ends[1]`) が第1の終了以内かは見ていません。
  - そのため「包含」を名乗っても、第2が第1の終了後まで続く入力が通る可能性があります。
  - interrupted_by も同じ検査で、割込み後に元区間が継続するかは未検査です。
  - 再現は未実行です。優先度は未判定です(影響範囲は確認していません)。
- 次の検査は確認しました。
  - occurrence が2以上 (interaction_cases.py:21-22)。
  - domain/edge の一意性 (interaction_cases.py:25-32)。
  - operation/phase/step 参照 (interaction_cases.py:37-41)。
  - same_edge / before の offset (interaction_cases.py:58-64)。
  - resource の same/distinct の union-find 矛盾検出 (interaction_cases.py:94-115)。
  - expectation の step 参照 (interaction_cases.py:116-120)。
- interaction_cases.py:79-80 のコメントのとおり、実際の動作検証ではなく区間の形状検査に限られます。戻り値は behaviorVerified=False です (interaction_cases.py:121, interaction_preview.py:345)。
- interaction_preview.py:
  - 手動JSON読込(1MiB上限は read_preview 側のため未確認)。
  - `lru_cache(maxsize=4)` (interaction_preview.py:90)。
  - profile 一致 (interaction_preview.py:145-146)。
  - 単一 domain 制限 (interaction_preview.py:98-99)。
  - matrix 最大50 (interaction_preview.py:268)。
  - page 最大100 (interaction_preview.py:246)。
  - 空セルは「登録なし」であり、未定義の確定ではありません。
- 未実装: Reset/Error 等の phase 挿入、シーケンス生成と frontier、FSM path、非同期 partial order、資源 binding の生成。
- 判定: PARTIAL。

## SEC-023 SAT/SMT 形式検査
確認:
- 2-state 全列挙は変数8個まで (boolean_trace_check.py:112)。
- 4-state は変数6個まで (boolean_trace_check.py:189)。
- guard が真の場合のみ検査します (boolean_trace_check.py:118-119, 198-199)。
- guard 充足なしは unknown で、vacuous success にしません (boolean_trace_check.py:126-127, 204-205)。
- 反例は入力、actual、expected を返します (boolean_trace_check.py:123-125, 203)。
- 4-state の guard が x の場合は unknownGuards に集計します (boolean_trace_check.py:196-197, 206)。
- literal は Boolean 0/1 のみで、4-state は x/z を追加します (boolean_trace_check.py:38-49)。
- 幅が1でない信号と、サイズ指定なしリテラルのビット演算は拒否します (boolean_trace_check.py:52-59, 89-91)。
- 値の網羅は小規模 oracle としては再利用できます。

制限と未実装:
- 2-state の `case_eq` と `eq` は同一扱いです (boolean_trace_check.py:83)。4-state では区別します (boolean_trace_check.py:157-159)。
- 型付き IR、BitVec、時相、BMC、SAT/SMT adapter、solver 証跡、反例 replay、solver 状態(UNKNOWN/TIMEOUT 等)の区別はありません。
- gap/overlap/conflict(C∧¬(G1∨…) など)の検査はありません。
- 判定: PARTIAL/REUSABLE(小規模 oracle のみ)。

## SEC-024 仕様未定義・矛盾 (gap_review.py)
確認:
- immutable な GapState (gap_review.py:13)。
- gap の revision/digest/profile/head の一致を要求します。不一致は GapConflict です (gap_review.py:43-45)。
- stale または再実行を拒否します (gap_review.py:46-47)。
- 理由は必須です (gap_review.py:48-49)。
- review は `verify_review` に委譲し、不成立なら状態を変えません (gap_review.py:50-54)。
- 限定 scope の確認: missing_units がある場合の confirm は `limited_scope_required` を verifier に渡します (gap_review.py:52-53)。ack の検証自体は verifier の責務です。
- reject には Anchor の反証が必要です (gap_review.py:82-83)。
- resolve は同一 recheck の digest/snapshot 一致と diagnostic_present=False を要求します (gap_review.py:86-95)。
- accepted_risk は resolved と別の disposition です (gap_review.py:71-72)。
- 永続化は呼出側責務で、モジュールは書込みません。
- interaction_preview.gap_candidates は症状ごとに GapRecord 候補を作ります。reviewState は常に candidate、disposition は open です (interaction_preview.py:222-230)。

未実装: 原因分類(抽出漏れ/仕様漏れ/モデル誤り等)、Finding の search manifest や reachability、独立反証、UI 連携。判定: PARTIAL。

## 仕様との矛盾
docs/ は変更していません。docs との照合は未実行です。

## 未達・未実行
- 動作確認と実行テストはすべて未実行です。上の「見込み」は静的読解の推測です。
- docs/ 仕様との突合は未実施です。
- 独立レビューは未実施です。
- 子イシュー作成、重複確認は未実施です。
