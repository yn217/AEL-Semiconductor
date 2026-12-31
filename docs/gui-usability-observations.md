# GUI-028 ローカル評価データの集計

評価担当者が用意した JSON をローカルで検証・集計する。GUI-029 の機能 Gate と人間評価は別に扱う。ここでの集計は承認や実測の独立検証を行わない。

```powershell
python -B tools/gui_usability_report.py tests/contracts/gui-usability-study-synthetic.json
```

標準入力には `-` を指定できる。出力は集計 JSON のみで、操作イベントや参加者 ID は出力しない。入力不正時は終了コード 1 を返す。添付例は合成データであり、人間評価の結果ではない。

## 入力

- `measurementType` は実測を提出する場合 `observed`、動作確認用は `synthetic` とする。仮説や AI の推測は実測として投入しない。実測の出所は評価担当者が別途確認する。
- `context` に `fixtureDigest`、`guiBuild`、`taskVersion`、`scorer` を指定する。値は識別子とし、氏名や設計原文を含めない。
- `tasks` は `usability_eval.validate_task` に適合する独立レビュー済みの課題定義とする。GUI や AI の出力を oracle にしない。
- `assignments` は `participantId`、`taskId`、`condition` を持つ。参加者 ID は研究内の仮名 `P01` 形式とする。同じ組は一度だけ割り当てる。
- `attempts` は同じ三つの ID と `status` を持つ。完了時は `decision` に課題の判断コードまたは `OTHER` を指定する。`evidence_viewed` は真偽値とする。`time` を指定する場合は reading、judgment、gui_wait、ai_solver_wait、recovery、total を秒単位で記録し、合計を一致させる。
- `events` は同じ三つの ID と `kind` を持つ。kind は click、key、input_chars、pointer_distance、scroll、screen_transition のいずれかとする。任意の `amount` と `durationMs` は非負の数値とする。キー内容、入力文字列、画面原文、認証情報、任意の payload は記録しない。未知フィールドは入力時に拒否する。
- `comparison` は任意で `baseline` と `candidate` に条件名を指定する。時間比較は両条件で測定済みの同一参加者・課題を対応させる。未完了・未測定数も示す。
- `gaze` は任意の視線観測リストとする。各行に割当と同じ三つの ID、真偽値 `consent` と `withdrawn` を指定する。同意なし・撤回済みの行は集計から除外する。同意済みの行には `durationMs`、`calibration`、`fixations` を指定する。校正状態は `VALID`、`FAILED`、`NOT_RECORDED` とし、任意の `errorDegrees` を記録できる。
- `fixations` は `aoi`、`startMs`、`endMs` を持つ時系列の非重複区間とする。AOI は target、comparison、condition、evidence、counterevidence、decision、warning、feedback のいずれかとする。未記録区間は欠測とする。校正が有効な試行のみ滞在時間、初回注視、再訪、遷移を集計する。pointer 操作量は視線の代替にしない。

未実行の割当は精度の分母に残る。時間は完了かつ測定された試行のみを集計し、操作ログがない群の操作数は不明とする。操作数の測定対象試行数も表示する。少数標本は警告し、対応比較では参加者単位で再標本化する。時間差だけで改善を認定しない。

評価計画、仮説、NASA-TLX、自由記述、同意と保存期間は適切なアクセス制御下で別途管理する。本ツールは画面録画、視線座標、個人評価の収集を行わない。入力前に同意を確認し、撤回時は元データと既存集計を保存方針に従って削除・再集計する。アクセス制御と保存期限は評価担当者が管理する。実際の GUI 操作と独立した採点を経るまで、人間評価は未実施として扱う。

## 問題と再試験

任意の findings に id、taskId、step、category、severity、reproduction、expected、actual、evidenceRef、improvement、retestCondition を記録できる。説明には参加者情報や機密原文を含めない。retest は guiBuild、result、evidenceDigest、reviewRef を指定する。観測データで元のビルドと異なる場合も報告結果として表示し、独立承認とは扱わない。
