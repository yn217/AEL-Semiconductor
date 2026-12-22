# 61 シミュレーション波形解析 v0.13

波形区間取得ではイベント数と転送量の残予算を残り信号に分配する。
未使用分は後続信号に回し、密な先頭信号が後続信号を排除するのを防ぐ。
各信号の省略開始 tick は `validBefore` で通知し、以降を未知として表示する。

## 1. 適用範囲
P0。既存17,27の詳細化。MVPは既存11の手動登録・閲覧・リンクを維持し、自動解析・外部実行は後続。既存19のschema v1を無断変更しない。

## 2. データ契約
拡張型候補: WaveArtifact, SignalBinding, TimeRange, SampleMarker。stable ID、snapshot/profile、instance、原文anchor、artifact digest、取得元、承認状態を保持。定義・候補・実行証跡を別管理。取得不能とゼロを区別。

## 3. 機能要求
VCDを初期adapter候補、FSDBは利用可能な正規SDK/変換経由。timescale、階層、alias、bit slice、X/Z、dump欠落、時刻精度を保持。イベント時刻とSV scheduling regionを混同せず、取得できないregionはunknown。大容量は区間取得と索引。

## 4. 処理・整合性
入力を版固定し、型・参照・適用構成・証跡の整合性を検査する。未対応のtool属性は原データを保持しunknownとする。09のRequirement→Acceptance→Obligation→Pattern→Checkpoint→Evidenceを維持。リンク存在だけで検証済みにしない。変更影響は10に従いstale化し、過去結果を保持する。

## 5. ブラウザWorkbench
左に仕様・期待タイミング、右に実波形、共通cursorとdomain別edge。信号追加、検索、radix、zoom、差分、checkpoint marker。 選択ID、snapshot、profileを共通Viewerで同期。戻る操作で選択とscrollを復元。発光なし、色と文字の併用、欠落根拠を明示。

## 6. API・CLI・MCP
20のsnapshot付き読み取りと診断契約を再利用。拡張endpoint/schemaは実装前レビューで確定。外部tool実行は自動承認しない。AI推定は候補として保持。

## 7. 評価・受入
X/Zを0にしない。異timescaleの時刻換算、dump gap、非同期edge、期待図と実測の区別を確認。
- V61-AT-01: 上記fixtureの期待結果を独立oracleで確認。
- V61-AT-02: 欠落・不一致・不明状態を区別。
- V61-AT-03: 原文、コード、検証証跡へ双方向移動。
- V61-AT-04: 異snapshot/profileの証跡を混用しない。
- V61-AT-05: 未実行・DEMOを実績に含めない。

## 8. 未決事項
正式schema/API、adapter実装、fixture実ファイル、性能測定、実ブラウザ試験は未実施。本書は初稿。

## 9. 詳細実装契約 v0.23（レビュー案）
### 9.1 データ
WaveArtifact {artifactRef,runId,format,tickUnit,sourceDigest,signalTableRef,coveredRanges}。SignalBinding {waveSignalId,instancePath,declaredRange,type,aliasGroup?,rtlSignalRef?,quality}。WaveEvent {signalId,tick,value,region?,sequenceWithinTick?}。tickは任意精度整数、時間単位は厳密な倍率で変換。valueは型付き0/1/X/Zまたは実数等の対応形式。dump gapは別区間。
### 9.2 索引と取得
VCD初期候補: header/scope/var/timescaleを読み、識別子aliasと階層を保持。時刻順イベント索引、一定間隔の状態checkpointまたは同等手法を作る。区間[t0,t1)取得ではt0直前の既知値と範囲内変化を返す。dump停止・未初期化・欠損範囲はunknown/gap。イベントがないことと観測なしを区別。FSDBは正規SDK/変換のみ。入力上限とキャンセルを用意。
### 9.3 時点評価
clock edgeとsample/postの対応は証跡の情報範囲に限定。VCD時刻だけでSV scheduling regionを復元しない。同一時刻の複数変化は取得できた順序を記録するがregionは推定しない。異domainは絶対時刻または因果リンクで対応。X/Zを0変換しない。
### 9.4 GUI
信号検索、階層、bit slice、radix、zoom/pan、共通cursor、checkpoint marker。期待図は別lane。可視範囲だけ取得し、間引き表示は「変化あり」を失わない集約（詳細zoomで原イベント）とする。既存Timing Chart Editorとの接続は95確定後。
共通のID・snapshot/profile・原文根拠は19/89に従う。正式拡張型と外部adapterは別契約レビュー。MVPの手動登録・閲覧・リンク範囲を維持。
### 9.5 詳細受入（未実行）
- WAVE-D01: 1nsと1000psの時刻一致。
- WAVE-D02: X/Zと0を区別。
- WAVE-D03: dump gapを直前値で埋めない。
- WAVE-D04: 区間先頭の直前値を取得。
- WAVE-D05: 同tickからregionを推定しない。
- WAVE-D06: 非同期clockの同cycle誤同期なし。

### 9.6 実装済みの変化点移動
登録 VCD の選択信号について、前後の変化点を SQLite の信号別時刻索引から検索する。表示区間や取得上限を越えても検索できる。dump の停止・再開も変化点として扱う。同一 tick 内の順序はこの移動操作では区別しない。
既存の波形 GET に signals、seekTick、direction（next / previous）を指定する。seekTick は排他的な基準時刻で、先頭の直前には -1、最大 tick の直後には最大値 + 1 を指定できる。応答の tick は十進文字列、該当なしの場合は null。区間取得用の引数との混在は拒否する。

### 信号名の部分一致検索

新規 VCD 索引は SQLite FTS5 trigram が利用可能な場合に信号名の索引を構築する。3文字以上の ASCII 識別子検索では候補を索引から取得し、LIKE で元の一致規則を確認する。短い検索、特殊文字、旧索引、FTS5 非対応環境では LIKE に戻る。索引構築中の SQLite 処理も取消対象とする。

Windows 10 / Python 3.10.9 / SQLite 3.39.4 の合成 20,000 信号、30 回の測定では、索引構築を含む VCD 処理は約166 ms、選択的な検索の p95 は trigram 1.66 ms、LIKE 3.97 ms だった。HTTP とブラウザ描画は計測外。結果一致も確認した。再測定は `python -B tests/wave_signal_search_scale.py --signals 20000 --samples 30` を使用する。

### 宣言ビット範囲と部分表示

VCD の `$var` にある範囲を信号名に保持する。昇順・降順・負の添字を区別し、選択信号の範囲を1024ビットまで表示できる。範囲指定がない信号は幅から `[width-1:0]` を使用する。宣言範囲と幅が一致しない場合は部分表示を無効にする。X/Z の拡張規則を保持する。変化点への移動は元信号単位で行う。索引形式を wave-v3 に更新し、旧索引は再構築する。

`node tests/wave_slices.mjs` と `python -B -m unittest discover -s tests -p test_waveform.py` で範囲・別名・値の投影を確認する。
