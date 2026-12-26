# 組合せ検証 機械可読データ契約 v0.26（DEV-019/020レビュー候補）
33〜36のデータ型の二重定義を整理する。本書と schemas/combination-record-candidate.schema.json が追加型の候補。既存19/record.schema.jsonの10 kind・project schema・API・DBは変更しない。正式統合時は別レビューでunionへの追加、loader/参照/Review対象、互換性試験を行う。候補ファイルを既存.saelへ配置して読み込ませない。
## 1. 正本と派生
|型|用途|保存|
|---|---|---|
|DecisionTable|軸・分割・出力・規則|追加正本候補|
|OperationDefinition|動作・phase・資源・階層|追加正本候補|
|InteractionCase|手動シナリオ・刺激・期待|追加正本候補|
|ExplorationPlan|版固定の有限列挙範囲と予算|追加正本候補|
|GapRecord|不足候補と検索範囲|追加正本候補|
|GapAction|不足の処置・前任・根拠|追加正本候補|
|CaseEvaluation|決定表の行・セル・派生状態|派生API/DB候補（schema $defs/caseEvaluation、root union外）|
既存Reviewを承認正本として使用する案。全record IDは既存19のproject一意ID規約。局所IDは親record内かつ同種配列内一意、参照は親ID+局所ID+種別。IDは再利用禁止。baseSnapshotIdはdraft由来であり現行版や承認を表さない。profileIdは単一profile。instancePathは表示用連結文字列でなく階層segment配列。M2はユーザー明示の階層・domain・資源IDを使用し、elaboration結果の存在を仮定しない。component/anchor/obligation等は既存kindを検査、domain/resource/observableは追加の手動カタログが必要（正式型未決）。空欄は情報不足であり存在証明ではない。
## 2. 期待値と規則
literalはbool/integer/bits/textのtagged union。integerは10進文字列で任意精度、bitsはMSB→LSBの小文字01xz、長さは宣言幅と照合。0とfalseは型違い。expressionはM2では非実行の原文記述。hold/dont_care/undefinedには根拠を必須としunknownには理由を必須とする。undefinedの明示規約と確認済み欠落は別の由来。欠落の確認はGapActionで管理し原文を捏造しない。
tableのselector未指定軸は全partition、指定軸の空集合禁止。規則は出力単位で照合。全域・排他・適用条件は承認済み分割と根拠を確認。domainConstraintsはM2で自動評価しない。優先順位の高い整数を優先する提案、全競合候補の明示順位/根拠と最高順位一意が必要。未承認規則、unknown、競合をdefinedにしない。型が異なるliteralは観測型との照合後に判定し、自然言語の意味同値を自動確定しない。
## 3. 時系列
34の旧 after は beforeの逆方向表示（保存はbeforeのみ）。occurrenceはoperationId+phaseId+stepRef、transactionLabelとresourceLabelsはcase内同一性を表す。stepはid,edge,domainRef,stimuli。期待は別配列でstepRef,observable,phase,expectation,obligationRefs。M2は単一domain。same_edgeは両occurrenceのstep edge一致・offset 0、beforeは正の差で[minOffset,maxOffset]内。during/overlap/interrupted_byの区間端はfrom/toからfromEnd/toEndまで、phaseと時点を明記しCoreで参照・順序・同domainを検査、人が動作意味を確認。前後関係の欠落や異domainを自動補完しない。resource sameの推移閉包とdistinctの矛盾を検査。未指定関係はunknown。
## 4. ID・digest
DecisionCaseのidentityは [tableId,profileId,[[axisId,partitionId],...]]、axis IDのASCII昇順、全軸一つずつ選択。UTF-8 compact JSON（空白なし、ASCII IDのみ）のSHA-256大文字hexを DC- に連結。snapshot/revision/期待値/画面表示順は含めない。評価版は別digest。ID変更が必要な意味変更は旧IDとの置換履歴を残す。
InteractionCaseはrecord IDを正本としsemanticKeyは重複検出用。条件/刺激、scope/profile、operation/phase、transaction/resourceの同一性、relation、観測対象/step/phaseを含む。期待値・根拠・表示名・局所IDは含めない。2 occurrence単純same_edgeでは両順序の正規化候補を生成して辞書順最小を使用。ラベルは各順序内で初出順の連番へ置換、stepはdomainとedgeで正規化。方向付きはfrom→toの順序を保持。高次や複雑な資源グラフは自動統合禁止。同一keyでも正本を無断削除しない。具体的なInteractionCase canonical serializerと全テストベクタは次のREV-02で確定する。
evaluationDigestは承認対象の条件・期待・根拠・観測時点・profile、関連recordの意味digestを含む。表示順や単なる位置移動を無条件にstale化しない19の規約を維持。期待変更時は既存record IDを維持して改版、現行評価と承認を再確認。identity範囲変更は新case候補と置換対応。canonical record digestの数値正規化は19の互換ベクタで確定する。
## 5. 承認・Gap処置
reviewState、applicability、reachability、stimulusLegalityは追加正本の任意入力から確定しない。Coreの派生結果。DecisionTableの有効Reviewは全軸/規則/期待の意味を対象とし、部分承認が必要なら別表または後続のfield Review設計。lifecycle=approvedだけでは無効。入力のReviewレコードも19の履歴・digest・profileと人操作の検証を必要とする。
GapRecordは候補の事実と検索範囲のみ。GapActionは処置要求で、既存Reviewで当該Actionの承認を確認して初めて状態へ反映。historyは有効Action chainから導出、元recordを上書きしない。Actionは対象gap ID/revision/digest、前任Action、理由、根拠、必要時現行再評価digestを持つ。初期candidate/open。confirm→confirmed/open、reject→rejected、request_input→needs_input（candidate/confirmed）、draft_ready→draft_ready、awaiting_change→awaiting_change、recheck→recheck、resolve→resolved、accept_risk→accepted_risk、reopen→openまたはcandidate。draft_ready以降の処置はconfirmedを要求、resolveはrecheckと現行診断解消を必須。reopenは明示承認と理由。入力意味変更はstale、未承認Actionは履歴候補のみ。分岐/循環/古い版は競合。既存ReviewのtargetIdでActionを参照可能にするのは正式統合後。書込のCAS・原子的保存はREV-02B。accepted_riskはPASSではない。
禁止刺激・到達性・適用性は独立。M2の人判断による適用除外と到達性根拠の正本型（既存Waiver/Reviewとの対応）は正式統合の残作業。初期値unknown、承認がなければ分母から除かない。
## 6. Core検査順
S1/S2既存安全path・形式検査→S3 ID/局所ID/参照/型/profile→S4 原文anchor→S5 Review有効性→S6 時間/資源/規則/Gap chain→S7 派生セル・診断。形式不正はSCH-001、参照IDはID-001/REF-001、時点はCOMB-003（追加候補）、資源はCOMB-004（追加候補）。未知の資料を0やPASSへ変換しない。意味不明と形式不正を分ける。集計は24/33〜36を優先。
## 7. 試験と残作業
tests/contracts/combination-schema-cases.json は正常形式7件・異常形式14件。check_combination_schema.py はDraft202012Validatorでメタschemaと各期待を検査する補助runner（jsonschema依存、未実行）。combination-semantic-cases.json はCoreの20件の受入契約、未実装。fixtureは仮ID/仮digestの隔離例であり、実FIFOの仕様漏れや承認を主張しない。
XREV-008/010/014/015に具体案を提示。正式な承認と既存loader統合、domain/resource/observableと適用判断の正本、完全なcanonical vectors、正式OpenAPI/DDL・独立レビュー・実試験は残る。MVP範囲を拡張しない。

## v0.28 追加契約
[手動カタログ・適用性](combination-catalog-contract.md) と [ケース同一性・承認遷移](combination-identity-review-contract.md) を優先する追加候補。追加型10 kind、resourceBindings必須。正式統合未済。

## v0.30 評価Digest・変更影響
[詳細契約](combination-digest-impact-contract.md) を追加。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。
## M2 正規契約への追加

`record.schema.json` v1 は DecisionTable に加え、OperationDefinition、
InteractionCase、参照先の DomainDefinition と ResourceDefinition を受け付ける。
Occurrence は InteractionCase 内の局所型とし、独立した record ID は持たない。
既存 record の形式は維持する。参照先の kind、profile、phase、domain、
資源ラベルと座標を loader で検査する。
構造検査は動作の正しさや承認を確定しない。その他の候補型は引き続き個別に扱う。
契約変更前の移設時ハッシュは contracts/LEDGER.json の move_sha256 に保持する。

GapRecord と GapAction も record v1 に追加した。GapApprovalEntry は
gap-record.schema.json と journal の履歴形式を使用する。GapAction の
対象は GapRecord に限定し、revision・digest・profile を照合する。
承認は既存の gap_approval と journal の権限・版照合を経て記録する。

Gap Workbench の操作権限はローカルの `.sael/human-review-policy.json`
の `actors` と `families.GAP` で指定する。設定例を示す。

```json
{
  "revision": "1",
  "actors": {"reviewer": ["gap-reviewer"]},
  "families": {
    "GAP": {
      "roles": ["gap-reviewer"],
      "actions": ["confirm", "reject", "request_input", "recheck", "resolve"]
    }
  }
}
```

設定や権限がない操作は拒否する。actorId はローカル操作時の申告名であり、
認証済みの本人識別を提供するものではない。
