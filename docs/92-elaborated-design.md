# 92 RTL Elaborated Design解析 v0.16

## 1. 範囲
P0。13/44/75/89を補完する初稿。既存MVPとschema v1の規範を維持し、拡張は契約レビュー後に導入。

## 2. データ契約
型候補: CompileProfile, ElaboratedInstance, NetBinding, GenerateScope。stable ID、snapshot/profile、provenance、入力digest、診断を適用可能な範囲で保持。仕様意図、候補、実行証跡を分離。

## 3. 機能要求
filelist、include、define、top、parameter override、generate、interface/modport、bind、packageを版固定。slang等のadapter候補を実測で選定。未対応構文を隠さない。

## 4. 処理・異常系
構文索引→elaboration→instance別symbol/port接続→driver/load→原文span。部分成功は範囲明示。実行時UVM階層は別証跡。
未対応・未判定・失敗を成功扱いしない。版変更時は依存結果をstale化。原文と履歴を保持。

## 5. Workbench・連携
20の版固定APIを再利用し、対象範囲、根拠、診断、未対応を表示。正式型/APIは実装前レビュー。AI候補は承認なしに正本変更不可。

## 6. 受入
- SYS-92-01: generate配列、異幅instance、未解決module、複数driver、マクロ原文を確認。
- SYS-92-02: 異snapshot/profileの混用を拒否。
- SYS-92-03: 失敗・中断・未対応を明示し、既存正本を保護。
- SYS-92-04: 独立oracle、再現手順、実行証跡を保存。未実行は合格にしない。

## 7. 未決事項
正式schema/API、実装、実fixture、性能・受入測定は未実施。初稿。

## 8. M3 Elaboration詳細（v0.19、レビュー案）
### 8.1 入力とAdapter境界
13のCompileProfileを優先し、profile ID、topModules、compilationUnits、orderedSources、includeDirs、defines、parameterOverrides、libraryMappings、languageMode、toolMode、allowedEnvironmentを固定。parser executable/version、引数配列、全参照file digest、外部ライブラリallowlistを入力digestに含める。include順とdefine順、compilation unitのmacro scopeを維持。shell展開禁止。MVP L1必須、M3でL3を拡張。
Adapter: probe()->capabilities、parse(profile,snapshot)->ParseResult、elaborate(profile,snapshot)->ElaborationResult。各結果にstage,quality,coveredFiles,coveredScopes,diagnostics,inputDigest,toolVersion。未対応項目を明示しL1成功からL3成功を推定しない。
### 8.2 パイプライン
1. project root内のfilelist/include解決、循環検査。2. 前処理、macro定義・呼出・展開のspan対応。3. syntax parse。4. package/import/typedef/parameter依存解決。5. topごとにinstance展開。6. generate if/for、instance array、override、bind、interface/modportを解決。7. port actual式・方向・幅変換を89のConnectionへ正規化。8. processとread/write/control依存を抽出。9. 参照・span・品質検査後snapshot公開。失敗scopeを列挙し旧snapshotを保護。再帰展開・未解決parameterに有限上限を設け診断。
### 8.3 Instance・Parameter
pathSegmentsは {kind=instance/generate/array_index,name,index?}。表示pathの文字列連結だけをidentityに使わない。escaped identifier、generate配列、同名別scopeを保持。定義参照は別ID。parameterBinding {parameterRef,source=default/instance_override/profile_override/derived,value?,typeRef,expressionSpan,resolution}。採用値の優先規則はSV frontendの解決結果を使用し、未知の場合は推測しない。幅はelaborationで解決した値と元式を保持。generate非選択枝はsyntaxには残るがactive instanceに含めない。
### 8.4 接続・依存
named/positional/implicit接続を区別し、未接続端子と未解決接続を別状態にする。連結・part-select・cast・extensionを89へ変換。inout/ref/interfaceは専用kindまたはunsupported。LHS/RHS/guard/clock/resetの原文spanを個別保存。blocking/NBAとcontinuous assignmentを区別し、複数processの順序を断定しない。function、動的index、alias、blackboxは保守的/unknown。構造driver/loadを実時間の伝搬と同一視しない。
### 8.5 変更影響
変更ファイル→include依存→definition→instance→接続/型/依存→trace候補の順に無効化。define/parameter/filelist変更はprofile digestに反映。単純な行移動による承認の扱いは10/19を維持。変更後の旧instance IDは自動で永続アンカーに置換せず再解決候補を作る。全再解析との比較試験が成立するまでは増分最適化を任意とする。
### 8.6 受入
ELAB-D01 同じmodule WIDTH=8/16の2instance。ELAB-D02 generate for 0..2と非選択枝。ELAB-D03 named/positional/未接続。ELAB-D04 連結と幅変換。ELAB-D05 macro定義・呼出span。ELAB-D06 package/typedef未解決時partial。ELAB-D07 blackbox端子を捏造しない。ELAB-D08 複数driverの型・scope区別。ELAB-D09 profile変更で旧結果を現行としない。ELAB-D10 Windows/Linux同一入力の正規化結果比較（parser版と経路差を記録）。

### Workbench のバックグラウンド展開

`POST /api/v1/elaboration/jobs` に `snapshotId` を渡すと固定版の展開を開始する。同一版の実行中ジョブを再利用し、同時実行は1件に制限する。`GET /api/v1/elaboration/jobs/{jobId}?snapshot={snapshotId}` で状態を取得する。キャンセルは同じ `snapshotId` を指定して `POST /api/v1/elaboration/jobs/{jobId}/cancel` を呼ぶ。書き込みには既存のセッションと確認ヘッダーが必要となる。

完了時のみ結果を版に紐づけて公開する。キャンセル時は途中結果を公開しない。既存の `GET /api/elaboration/{snapshotId}` は引き続き利用できる。展開上限とワーカーの20秒制限は維持する。

階層画面では同じ `definitionRef` を持つ展開済みインスタンスのパラメータとポート幅を比較できる。
既存 GET に `definition` と `offset` を指定すると、該当定義の比較結果を8件ずつ返す。
幅が未解決の場合は不明として表示し、展開やポートの上限に達した結果は部分表示とする。
画面の強調は表示中の比較ページ内の差分を示す。
