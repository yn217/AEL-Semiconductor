# 19 MVP機械可読スキーマ・データ検査契約 v0.4

## 1. 適用範囲と優先順位
MVP (M0–M2) の実装契約を schemas/project.schema.json と schemas/record.schema.json に定義する。JSON Schema Draft 2020-12。YAML入力は安全なJSON互換サブセットを読み込んだ後に検証。JSONでも入力可能。02/08/09/10の例は説明用であり、フィールド名、列挙値、必須項目が異なる場合は本書とschemaを優先する。Componentの `extensions.semiconductor` v1 はparameters、profile override、clock/reset domain、Bits幅式の限定サブセットを含み、型検査器がオフラインcheck時に導出する。`rtlArtifactId`/`rtlModule`の組は選択profileの完全L1 ANSI module interfaceとport方向・幅を照合する。`rtlTopModule`/`rtlInstancePath`の組はorderedSourcesを検査して明示instance経路のnamed port集合とparameter override値を検査する。接続expressionの実signal解決や幅伝播を含むelaboration、12の完全な式言語、Operation/Invariant評価は未実装。

## 2. ファイル配置
sael.project.yaml はproject schema。各 .sael 以下のYAML/JSONファイルは1 record。ディレクトリ名に意味を依存せず kind で分類。複数record配列は後続。アプリは同じIDの複数正本を拒否。project設定でspec/rtl/verif/sidecar roots、ignore、profilesを明示。正本外の索引とUI状態は.gitignore。
|kind|標準フォルダ|
|---|---|
|Requirement|requirements|
|Component|model|
|Artifact|artifacts|
|Anchor|anchors|
|VerificationObligation|obligations|
|VerificationPattern|patterns|
|Trace|traces|
|Review / Waiver|reviews / waivers|
|EvidenceRun|evidence|
Artifactは原文・RTL・SVA・テスト・ログなどの参照。sourceAnchorsはAnchor ID。Anchorはartifact ID、anchorKind、locator、snapshotの内容hashとspan。pattern_fieldは元パタンYAMLをArtifactとして登録し、安定fieldIdで解決する。Traceのfrom/toは {id,fieldId?}。fieldIdはRequirementのacceptance ID、またはPatternのstep/checkpoint ID。Trace.anchorsは {anchorId,role,order} の配列。Reviewを別レコード化し、traceに承認済みフラグを手入力しない。

## 3. ID、ハッシュ、座標
record IDはproject内一意かつ再利用禁止。acceptance IDは親Requirement内、precondition/step/checkpoint IDは親Pattern内で一意（同一Patternの全field ID間で重複禁止）。参照は親ID+field ID。obligationはrequirementId+acceptanceId+profileIdを持つ。viewpoint IDは09のFUNC/BND/CONC等を使い、CDCとRDCは別IDにする。表示名は別管理。
SHA-256は64桁小文字hex。原ファイルdigestは生バイト、record digestはUTF-8の決定論的JSON（キー昇順、配列順維持、数値正規化はライブラリ間契約試験）。承認対象digestは関連from/to/anchor/profileの意味を含む。実装段階でテストベクタを固定する。位置だけが変わり同一構文が一意なら、元ファイルhash変更だけで承認を無効化しない。byte offsetと行列の変換は13に従う。endはexclusive、start<end、行列は1-based。形式上正しくても範囲外なら拒否。

## 4. 検査順序
S1 安全なパスとファイル列挙 → S2 YAML/JSON構文・schema（format検査を有効化）→ S3 ID/参照/型/適用性 → S4 原文hash/span/構文解決 → S5 レビューdigest → S6 検証義務・証跡 → S7 診断/マトリクス。
S2不正レコードは索引の正常集合に含めず、診断に残す。下流判定に必要な入力が失敗ならunknown/blocked、成功扱い禁止。
|ID|機械検査|
|---|---|
|SCH-001|必須、型、未知フィールド、列挙、schemaVersion|
|ID-001|ID重複、履歴上の再利用、ローカルfield重複|
|REF-001|参照欠落、fieldId対象外、profile不在|
|TRC-002|関係端点のkind/role不整合|
|ANC-001/002|欠損・範囲不正/多義|
|ANC-003|複数spanの一部欠損、順序重複|
|REV-001|承認対象の意味digestまたはprofile不一致|
|REV-002|レビュー履歴の分岐・循環・不整合|
|TRC-001|leaf要求の必須関係未充足|
|VP-001|期待/観測点/義務不足、刺激参照不正|
|VP-002|パタンのrequirementsと義務参照の要求集合不一致|
|COV-001|観点/適用性未決、NA承認欠落|
|EV-001|run入力版/profileと現行不一致|
|EV-002|証跡欠損、PASS/FAIL根拠なし、重複結果|
|EV-003|runId再使用、実行時刻逆転、manifest競合|
|HIER-001|要求/Component親循環|
|SEC-001|絶対パス、越境、symlink、禁止形式|
診断はruleId,severity,entityId?,artifactId?,span?,profileId?,message,blocking,waiverId?。severityとblockingは別。waiverは対象rule+entity+digest+profile+期限を全て照合。無効なwaiverは元エラーを消さない。

## 5. 関係の型
Requirement -> Requirement: refines（親から子、parentと整合）
Requirement -> Component: allocated_to
Requirement -> Artifact(rtl): implemented_by
Requirement/acceptance -> VerificationPatternまたはArtifact(sva): verified_by
VerificationPattern/step -> Artifact(test/uvm): realized_by
VerificationPattern/checkpoint -> Artifact(sva/checker/coverage/test/uvm): observed_by
VerificationPattern/checkpoint または Artifact(sva) -> EvidenceRun: evidenced_by
Requirement -> Artifact(diagram/timing): illustrated_by
depends_on/affects/conflicts_withは登録済みrecord間（Review/Waiver/EvidenceRunを除く）。constrained_byはMVPのConstraint未実装のためunsupported。
RTLや検証コードへの細粒度関係には1個以上のanchor必須。全anchorはto Artifactに所属。ファイル単位でしか指定できない場合は例外理由と人レビューが必要、MVPの詳細充足には算入しない。
Trace origin=ai はproposalMetadata必須。review対象はTrace/Requirement/VerificationPattern/VerificationObligationなどの正本。最新Reviewは previousReviewIdの鎖から導出し、分岐なら競合。lifecycle=approved単独では承認済みとしない。

## 6. 検証計画と証跡の検査
obligationのacceptanceIdは親Requirement内に存在、profileIdは要求の適用profile内。NAは有効なReviewと理由が必要。Pattern.expectedのstimulusRefは当該Patternのstimulus ID。obligationRefsは存在し、対象profileが重なること。集計はprofileごとの適用条件を照合。
EvidenceRun.resultsは(patternId,checkpointId)で一意。PASS/FAILには根拠Artifact IDとreason、可能ならspan。artifactIdはrunのartifactsに含む。run終了成功やcoverage hitだけでPASS生成禁止。入力digestが不一致ならstale、syntheticはDEMOとして実績除外。複数run合成は承認済み規約がない限り行わない。
schemaは形式検査のみ。上記の外部参照・ハッシュ・承認・実行意味はCoreルールで検査する。

## 7. 検証と移行
schema自身をmetaschemaで検証し、各kindの正常/異常fixture、未知version、重複キー、欠損参照、日付形式、範囲逆転、profile不一致、合成証跡を試験。schema変更は破壊的変更ならschemaVersion増加、旧版のdry-run migration、元データ保持。未知versionを推測で読まない。

## v0.26 追加型のレビュー候補
[組合せデータ契約](../combination-analysis/combination-record-contract.md) と schemas/combination-record-candidate.schema.json は隔離した追加型。現行record.schema.jsonの10 kindは変更しない。正式統合前は既存loaderで候補型を受け入れない。

## v0.30 評価Digest・変更影響
[詳細契約](../combination-analysis/combination-digest-impact-contract.md) を追加。 意味射影、依存閉包、評価・承認・証跡の分離、失効条件を定義。候補契約であり正式統合・実行試験は未済。

## EvidenceRun のコマンド記録参照

任意の `commandArtifactId` は run の `artifacts` に含まれる log Artifact を指す。指定時は JSON のコマンド引数配列をコンパクトな Python JSON 形式で符号化し、`inputs.commandDigest` と照合する。不一致は EV-003 で blocked とする。省略時は従来どおりコマンドの照合状態は未確認。照合は実行者の認証を提供しない。
