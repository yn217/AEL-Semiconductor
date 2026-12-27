# STR-01 仕様・RTL意味単位トレーサビリティ詳細契約（候補）
[10](10-link-resolution-and-impact.md)、[13](../hardware/13-sv-ingestion-contract.md)、[03](../workbench/03-workbench.md)、[UX-R3](../workbench/workbench-command-grouping-ribbon-contract.md)を補足。既存正式契約を変更しない。
## 1 仕様分解
RequirementAtom候補: atomId,requirementId,sourceSpans[],role,subject,predicate,conditionRefs[],effectRefs[],temporalRef,profileRef,polarity,modality,reviewState,digest。role=condition/acceptance/datapath/state_update/storage/output/priority/timing/reset/exception/configuration/inhibition。原文の否定、例外、AND/OR、量化、優先順位を保持。条件と効果の結合を失わない。原文にない動作を補完せずunknown/spec_gap。AI抽出は候補。分割・統合時は旧ID履歴を保存。
## 2 RTL意味範囲
CodeFragment候補: fragmentId,snapshotId,profileId,artifactId,originalSpans[],expansionSpans[],syntaxKind,qualifiedScope,symbolRefs[],accessRole,controlContext,clockResetContext,fingerprint,analysisLevel。byte offset半開区間、13の位置変換。条件式、LHS/RHS、個別識別子、event control、else/case branchを分離。macro定義/呼出、generate instance、parameter値を混同しない。L1構文とL2意味、L3 elaborationを区別。
## 3 関係
SemanticTrace候補: traceId,atomId,fragmentRefs[],relationRole,necessity,groupId,profileRef,sourceDigest,targetDigest,dependencyDigest,origin,rationale,reviewState,resolutionState。多対多、全必須spanのAND、代替実装はprofile付きORを明示。既存link IDを親とする補助候補であり新schema正式採用前に正本へ書込禁止。直接実装と間接依存、宣言と実際の動作、実装と検証を区別。リンク存在は機能正当性を意味しない。
## 4 候補探索
原文anchor確定→atom分解→対象IP/profile限定→明示タグ/名前辞書→AST/symbol検索→read/write/control依存展開→候補根拠提示→人の承認。名前一致だけで確定しない。候補に正本span、role、適用条件、検索根拠、反証、解析不足を添付。AI confidenceを承認に変換しない。検索打切り・未解析範囲を表示。逆引きは同じtrace IDを使う。
## 5 充足表示
atomごとに未関連/候補のみ/部分関連/承認済み関連/曖昧/失効/対象外候補を表示。分母は承認済み適用atom、未分類件数別表示。必要な条件・効果・時点の欠落は部分関連。コードに対応仕様がない場合は未説明コード候補とし、dead codeやバグと断定しない。構造関連率、意味レビュー、実行検証を独立表示。
## 6 変更
空白・通常コメントのみの移動は10の一意性・依存同一条件で位置更新可。演算子、定数、幅、符号、条件、優先順位、clock/reset、parameter、macro/include変更は関連atomを再レビュー。複製/削除/解析不能は曖昧またはmissing。旧承認を現行へ自動継承しない。
## 7 GUI
仕様確認タブの関連付けgroupに意味単位表示、候補確認、逆引き、リンク下書き。原文を維持し選択atomのみ精密強調。RTLの対応式を同色・番号で表示、選択中直接線最大3本、残りは一覧。条件/効果/時点を右または下dockで切替。未関連atomから原文へ移動。AI判断は別dock、根拠と版を表示。既存の左右/上下比較、pin、履歴、selection tokenを維持。
## 8 受入候補
STR-T01 条件と効果分離、02 AND/OR保持、03 否定、04 例外、05 優先順位、06 複数RTL span、07 多要求同一式、08 宣言と実装区別、09 同名別module、10 macro原文、11 generate/profile、12 clock/reset、13 部分欠落、14 逆引き同一ID、15 コメント移動、16 条件変更失効、17 複製曖昧、18 AI候補非承認、19 未説明コード、20 GUI関連線とdock。実fixtureと独立期待値を次段で作成。全件未実行。
## 9 優先工程
STR-02 原文分解・意味IR、STR-03 AST/symbol/依存索引、STR-04 候補探索・ランキング、STR-05 手動/AIレビュー、STR-06 変更追跡、STR-07 FIFO/AXI/CDC実fixtureと精度評価、STR-08 製品API/GUI統合。既存Oracle詳細化は保留し並行可能。正式schema/API/DDL、製品実装、受入未済。

## 候補束の role 充足検査

`semantic_trace_bundles.evaluate_bundle` は明示された必須 atom/role の代替集合を、指定した一つの候補束について検査します。版・profile・索引が異なる候補や断片、矛盾候補は充足に含めません。束ごとの不足を保持し、別の束の候補を合算しません。

判定は構造上の候補有無です。原文 span の実在性と意味整合、接続経路の妥当性、承認は別途確認します。結果は常に候補・機能未評価として返します。`python -B -m unittest discover -s tests -p test_semantic_trace_bundles.py` で確認できます。
