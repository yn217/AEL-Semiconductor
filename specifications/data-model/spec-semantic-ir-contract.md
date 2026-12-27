# STR-02 仕様文章分解・意味IR詳細契約（候補）
[STR-01](../traceability/spec-rtl-semantic-trace-contract.md)の詳細化。原文を正本としIRはレビュー対象の派生物。RTLから逆算した条件を仕様に混入させない。
## 1 入力と位置
Markdown見出し/段落/箇条書き/表/脚注/数式/参照を抽出。PDF等は別adapterの精度を明示。SourceSpan={artifactId,snapshotId,byteStart,byteEnd,contentDigest}、半開区間。表は行列見出しとセルの複数spanを保持。引用先を展開しても原文位置を失わない。OCRや解析不能はunknown。
## 2 IR
Requirement={id,sourceSpans,applicability,obligations[],reviewState}。Obligation={id,requirementId,guard,effects[],timing,exceptions[],priorityRef,modality,sourceSpans,unresolved[]}。Atomは条件・効果等の精密spanとroleを持つ。式ASTは literal/ref/not/and/or/eq/ne/lt/le/gt/ge/add/sub/bit_slice/concat/previous/unknown。各nodeにnodeId,sourceSpans,typeRef。型は bool/logic4/bitvector/int/enum/time/unknown、幅・符号・単位を明示。未定義の型を推測確定しない。refは仕様用語ID、RTL symbolへの対応は別承認record。and/orは入れ子保持、短絡評価を仕様にない限り仮定しない。
## 3 効果・時点
effect={kind,target,expression,sourceSpans}、kind=assign/increment/hold/emit/accept/reject/forbid/unknown。複数effectは既定で順序未指定、明示同時/順次を別属性。timing={trigger,domain,edge,phase,latencyMin,latencyMax,unit}、不明値はunknown。禁止はforbidとして保持し、単なる条件不成立と区別。例外はguardと適用先を明示。優先順位は有向辺で保持、循環はconflict候補。優先順位がないことを同順位と解釈しない。
## 4 分解手順
原文境界→参照解決→用語候補→条件/効果/時点抽出→例外/優先順位→型・単位検査→未定義診断→人のレビュー。各段階の入力digestと生成元を保存。AIは候補のみ。原文にない条件を補完しない。表の空欄、dash、dittoは凡例に従い、未定義ならunknown。複数解釈を別候補として保持。
## 5 例
「FIFOが空でなくRead要求がある場合、データを出力しRead Pointerを更新する」: guard=and(not(empty),read_request)、effects=[emit(data),assign(read_pointer,unknown)]。更新量、clock、latency、reset優先は原文にないためunknown。RTLの+1やposedgeを根拠に仕様確定しない。「Full時はWrite禁止。ただし同時Read時は許可」: forbid(write_accept)の例外guard=read_accept候補。Read要求と受理の区別が原文で曖昧なら用語未解決。AXIの同一ID順序はID scopeと観測eventを別指定。
## 6 検査
INVALID_SPAN,UNRESOLVED_TERM,UNKNOWN_TYPE,UNDEFINED_TIMING,AMBIGUOUS_SCOPE,UNDEFINED_PRIORITY,PRIORITY_CYCLE,CONFLICTING_EFFECT,UNDEFINED_TABLE_CELL,UNRESOLVED_REFERENCE。診断は候補、原文根拠と適用profileを添付。排他的guardの効果を矛盾としない。排他性を証明できなければunknown。IRの構文妥当性と意味承認を分離。
## 7 IDと変更
原文snapshotとIR版を固定。atom/obligation IDは承認済み同一性にのみ継承。分割/統合はsupersedes関係。内容digestは意味射影と原文digestを別管理。空白変更でも表構造・数式・コード例の意味変化を確認。旧IRを現行として表示しない。
## 8 GUI
仕様確認タブ→関連付けgroup→意味単位表示。原文を主表示、条件/効果/時点/例外/未定義を右下dockに分類。選択で原文spanを強調、RTL候補は別状態。AND/ORの木と表表示を切替。承認は原文・IR差分を確認して行う。AI結果は別記録。
## 9 受入候補
STR2-01 AND/OR入れ子、02 否定、03 複数効果、04 更新量未定義、05 clock未定義、06 latency範囲、07 例外、08 優先順位、09 循環、10 禁止、11 表見出し、12 空欄、13 脚注、14 単位、15 幅符号、16 同名用語、17 profile、18 複数解釈、19 原文span、20 RTL由来補完拒否。固定fixture・schema・実装・試験は未済。既存正式契約変更なし。

## 構造化受入条件の解析

`spec_expression.py` は要求レコードの condition フィールドから AND/OR、否定、比較、括弧、整数と基数付きリテラルの構文木を生成する。位置はフィールド内の UTF-8 byte 半開区間。型は未確定とし、対応外構文や上限超過は原文を保持した unknown を返す。

要求からRTL候補画面で構文木を展開できる。仕様文書からの自然言語抽出、原文内の細粒度位置対応、複数効果・時点・例外の完全な意味解析は未実装。RTLによる補完や自動承認は行わない。

構造化受入条件の単一観測等値、pre/sample/post の明示表記、参照先の未解決状態、例外原文も候補として表示する。複数効果や自然言語の保持・禁止表現は未解釈として残す。時点表記から clock や latency を推定しない。

対象試験は `python -B -m unittest discover -s tests -p test_spec_expression.py`。
