# AIタスク計画 Workbench

SEC-009 の計画は原文台帳、識別台帳、構造 manifest を読み、主原文と補助文脈を区別します。
共通観点と確認済み IP 帰属を使い、義務を shard 単位で割り当てます。
未取得の原文、図、未解決参照は未処理のまま blocked にします。

```powershell
python -m planner_workbench --scope-db .sael/coverage/source.sqlite3 --identity-db .sael/coverage/identity.sqlite3 --structures .sael/coverage/manifests --ip-manifest .sael/coverage/ip-scopes.json --common-results .sael/coverage/perspectives.sqlite3 --ip-results .sael/coverage/ip-perspectives.sqlite3 --scope scope-1 --output .sael/coverage/plans.sqlite3
```

上記は計画の概要を表示します。保存・中断後の再開には `--write` を指定します。
入力が変わった場合は別の出力先を使用してください。Workbench は
`.sael/coverage/plans.sqlite3` を表示します。分割・統合は同一 shard 内で差分と予算を確認して保存します。
元の shard は履歴に保存します。計画作成は AI 実行や処理完了を意味しません。

`--policy`、`--model`、`--passes` は JSON ファイルを指定できます。
モデル能力が不明なら保守的な上限を使用します。複数の独立 pass を指定した場合、
既存結果に pass 別証跡がないため再確認が必要です。

## SEC-010 予算と品質ポリシー

各タスクに入力内訳、出力・推論予約、品質上限、profile/policy revision、
推定方式、診断を持つ budget manifest を付与する。実測 usage がない場合は null のまま保持する。
既定の profile は未確認の保守的な仮設定であり、実モデルの上限を示さない。
分割前の上限には各 workload の品質上限の最小値を採用する。

ローカルの承認履歴は次の CLI で管理できる。外部送信は行わない。

```powershell
python -m planner_budget --db .sael/budget-policy.sqlite3 show
python -m planner_budget --db .sael/budget-policy.sqlite3 propose-profile profile-config.json
python -m planner_budget --db .sael/budget-policy.sqlite3 approve PROPOSAL_ID --actor reviewer --reason "profile review"
python -m planner_budget --db .sael/budget-policy.sqlite3 propose evidence.json --independent-reviewer reviewer
python -m planner_budget --db .sael/budget-policy.sqlite3 rollback 1 --actor reviewer --reason "restore"
```

提案は承認まで適用されない。evidence は fingerprint、runs、evaluations、manifests を含む JSON。
runs は profileId、profileRevision、workload、size、fingerprint と実行指標を持つ。
evaluations は workload、size、fixtureId、recall、precision、mutationDetection、fingerprint を持つ。
拡大には独立レビューと同一 fixture の品質比較が必要。実測 manifest のみ補正候補に使う。
計画 CLI に --budget-policy-db を指定すると承認済み最新版を使用する。
画面の予算プレビューは選択 shard の再計画のみで、品質評価や設定適用は行わない。

## SEC-011 実行台帳

AIタスク計画画面の「永続実行台帳・再開」で選択タスクの shard 台帳を作成し、
取得、停止要求、再開、期限切れ lease の復旧、手動結果登録を行う。
台帳は .sael/coverage/runs/ に shard digest 別で保存する。
計画変更後の旧台帳は現行計画に混入させない。
結果 JSON は attempt、generation、inputDigest、results を含む。
results のキーは引継ぎ JSON の obligationId と一致させ、
各値に obligationId、inputDigest、原文 occurrenceId と digest を含む evidence を指定する。
未登録義務は台帳から再計算し、同一結果の再送は冪等に扱う。
実行中の停止要求は結果確定まで PAUSE_REQUESTED として保持する。
期限切れの結果は拒否し、復旧時に検査済み確定結果のみを再開位置の根拠とする。
staging は自動承認せず、独立した確認と再登録が必要。
外部 AI の起動や送信は行わない。

## SEC-012 JSONL 完全性検査

実行台帳で lease を取得後、引継ぎ JSON から attempt と generation を確認する。
操作「JSONL 完全性プレビュー」「JSONL 検査・登録」では結果 JSON 欄に
attempt、generation、raw（1行1 record の文字列）、finish、usage を指定する。
finish と usage が取得できない場合は null とする。
record は taskId、attemptId、sourceOccurrenceId、perspectiveId、version（文字列）、
passId、inputDigest、result、evidence を持つ。
REQUIREMENTS は空でない requirements、NO_REQUIREMENT と NOT_APPLICABLE は
reason と scope を必要とする。evidence に occurrenceId と digest を指定する。

重複キー、破損行、版不一致、根拠不足は隔離し、有効な独立 record のみ確定する。
終了情報と義務充足は別に表示する。原文節の分母が未検証の場合は意味的診断を UNKNOWN とする。
意味的診断は attempt、diagnostic、certainty を指定し、担当と理由を記録してレビューする。
診断の承認は確定済み結果を上書きしない。

## SEC-013 構造化出力契約

現行の登録経路は candidate-1 の構造化契約を必須とする。
「構造化 JSONL プレビュー」「構造化 JSONL 検査・登録」で attempt、generation、raw を指定する。
引継ぎ JSON の contractHeader を先頭行に使用し、各 obligation は primary のキー、
原文 locatorRef と原文に存在する quote に結合する。
終端には type=trailer、returnedCount を指定できる。未到着でも検査済み独立 record のみ受理候補となる。
format は既定 jsonl。json-array と fenced-jsonl は明示選択時のみ変換し、変換履歴と原出力を保持する。
破損した配列は修復しない。PARTIAL は確定済み義務に含めない。
NO_REQUIREMENT と NOT_APPLICABLE は scopeChecked に原文 locatorRef を指定する。
旧 JSONL 診断はプレビュー用であり登録には使用できない。
Schema は contracts/schemas/ai-structured-stream-candidate.schema.json と参照先の
ai-structured-output-candidate.schema.json。参照はローカルに限定する。
構造受理は意味レビュー完了を示さない。

## SEC-014 原文・要求の根拠台帳

実行台帳の選択タスクで状態を取得し、担当と理由を入力して「原文・要求の根拠台帳」を開く。
確定済み構造化候補からリンクを投影し、差分プレビュー後に保存する。
引用は原文の occurrence 内 Unicode code point 半開区間として検査する。
同一引用が複数ある場合は自動選択しない。文境界は候補であり、原文節の分母は暫定とする。
表・図などの元 locator は原文索引に保持する。画像の意味認識は未確定とする。

手動 field リンクは requirementDraftId、fieldPath、documentRevisionId、occurrenceId、
start、end、role を指定してプレビューする。位置は occurrence 内の半開区間。
意味判定はリンク選択後に担当・理由とともに差分を確認して保存する。
引用一致、位置検査、意味支持、原文側の未対応・部分対応を別表示する。

## SEC-015 否定判定レビュー

実行台帳で状態を取得し、「要求なし・対象外の独立レビュー」から一覧と集計を開く。
構造受理された NO_REQUIREMENT / NOT_APPLICABLE は承認待ちとして扱う。
操作 JSON の command は kind=propose、id、evidence、negativeDecision を指定する。
evidence は ID をキーとし、occurrenceId、locatorRef、quote を持つ。
negativeDecision は scope、reasonCode、reason、evidenceRefs、searchedOccurrenceRefs、
unresolvedReferenceRefs、applicabilityRuleRef を持つ。
局所判定では LOCAL_OCCURRENCE と対象 occurrence のみを指定する。
未取得参照や不完全な探索は承認できない。IP 全体の不存在は横断探索証跡が必要となる。

NOT_APPLICABLE は kind=rule で人間が確認した版付き規則と根拠付き facts を登録する。
規則の appliesWhen は eq / and / or / not の AST とする。
未確認・競合する事実を FALSE に変換しない。
独立確認用原文を出力し、kind=independent の observation に found と evidence を記録する。
提案者と異なる確認者の結果を必要とし、kind=decide の人間判断で承認・却下・保留する。
kind=reopen で再開し、kind=rediscover で新たな要求候補を保存できる。
各操作は差分確認と担当・理由の記録を経て保存する。
返却率、否定判定率、レビュー率、承認率と未解決数の分母は別に保持する。

## SEC-016 分析 Pass

既存計画 DB を基準に pass policy を生成できる。

```powershell
python -m pass_workbench policy --plan-db .sael/coverage/plans.sqlite3 --profiles MODEL-A MODEL-B --max-passes 2 --output passes.json
```

planner_workbench の --passes passes.json で別名の plans-*.sqlite3 に計画を保存する。
全 shard 保存後、既存計画 fingerprint を指定して明示的に切り替える。

```powershell
python -m pass_workbench activate --root . --name plans-AB.sqlite3 --expected-active CURRENT_FINGERPRINT
```

切替時は旧 DB を保持する。観点限定 Pass は policy の --perspectives に観点 ID を指定する。
Pass は scope、原文×観点×版の集合 digest、prompt と分割版に結合する。
独立入力は実行台帳で lease 取得後に生成し、digest を記録してから構造化出力を登録する。
先行回答を含まない入力のみを生成する。手動実行環境の隔離は未検証と表示する。
セッション識別子は任意の非秘密ラベルとし、同一 shard 内の Pass 間再利用を拒否する。
混入報告は履歴に残し、該当 attempt を比較対象から隔離する。
モデル多様性と認知的独立性は保証しない。Pass matrix はページ単位で表示する。

## SEC-017 Pass 間比較

実行台帳で状態を取得し、「Pass 間の意味的差分」で左右 Pass を指定する。
比較対象は両 Pass で受理され、盲検入力記録が有効な共通義務に限定する。
未返却、対象外、隔離、未確定を片側要求の欠落と混同しない。
候補は同一義務内の根拠引用・信号・記述索引から探索し、上限到達時は SEARCH_INCOMPLETE とする。
原文側の未対応節は共通欠落候補として表示し、意味的欠落の確定とはしない。

形式モデルを指定する場合は kind=BOOLEAN_2STATE、signals、assumptions、
approvedBy を含む JSON を入力する。approvedBy は確認担当者を指定する。
形式検査は宣言された二値モデルの guard と effect に限定する。
時相、四値、数値幅、自然言語の意味支持は別途レビューを要する。
プレビュー、保存、差分レビューは担当と理由を記録する。
保存済み比較は入力や受理結果が変わった場合に stale と表示する。
