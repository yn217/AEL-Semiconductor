# v0.99i 実行計画・依存閉包検査（候補）

## 適用範囲
[現行v0.99f計画](../../tests/readiness/contract-runner-plan-v099f.json)の20 runnerを対象とする。[候補Schema](../../contracts/schemas/contract-runner-plan-candidate.schema.json)は現行形式の読取契約であり、正式実行許可を与えない。[v0.99h](contract-harness-isolated-execution-contract.md)の隔離実行に先立つ。

## 検査順序
1. UTF-8 JSONを読み、重複キー、不正数値、未知フィールドを拒否。Schema Draft 2020-12で形式検査。
2. 独立承認された基準commitとrunner台帳を照合。集合の欠落・追加・重複を拒否。20という件数だけでは一致としない。
3. pathをPOSIX相対表現に限定し、空要素、.、..、絶対path、Windows予約名、末尾dot、大小文字衝突、symlink/junctionを拒否。実ファイルは基準treeの通常blobに限定。
4. runner pathとargv[1]を一致させ、runtimeとargv[0]の対応を確認。実行時は環境manifestで固定された実行ファイルへ解決しPATH探索に依存しない。
5. runner・入力のblobを基準treeとcheckout bytesの両方で照合。同一pathに異なるblobを宣言した場合は拒否。
6. dependsOnRunnersを有向グラフ化。未知参照、自己参照、循環を拒否。辞書順でtie-breakするtopological sortを採用。先行runner失敗時は後続をblockedとする。
7. 間接依存を固定点まで展開し、未解決依存を列挙。静的検査成功と実行許可を分離する。

## 依存閉包
依存辺は sourcePath, targetPath, kind, discoveryMethod, sourceSpan, resolutionStatus を持つ。kindは import/include/data/runtime/package/generated のいずれか。起点runnerから到達する全辺を探索し、訪問済み集合で循環importを停止する。runner間実行順の循環は禁止だが、ソースimport循環は別診断とする。
Python import、Node import/require、JSON/SQL読取、子process、環境変数由来pathを対象とする。静的に解決不能な動的pathはunknown。外部packageは名前だけでは不十分で、版、lockfile、配布物digest、runtime版を固定する。実行時観測は追加証拠であり、未実行分岐の完全性を証明しない。

## 判定
formatValid, baselineMatch, runnerSetMatch, directInputsMatch, graphValid, closureStatus, environmentPinned, isolationQualified を独立記録する。closureStatusは direct_only / unresolved / verified の3値。verifiedには依存一覧の独立レビューと隔離実行時の許可外アクセス拒否が必要。現行計画はdirect_static_onlyなので正式実行許可はfalse。調査実行はv0.99hの別許可を要する。productAcceptanceは常にfalse。

## 受入候補
| ID | 条件 | 期待 |
|---|---|---|
| PLN-01 | 現行形式20 runner | 形式検査対象、正式許可なし |
| PLN-02 | JSON重複キー | 拒否 |
| PLN-03 | 未知フィールド | 拒否 |
| PLN-04 | runner欠落 | 集合不一致 |
| PLN-05 | 同一pathの重複 | 拒否 |
| PLN-06 | 基準commit不一致 | 拒否 |
| PLN-07 | ../参照 | 拒否 |
| PLN-08 | Windows予約名 | 拒否 |
| PLN-09 | 大小文字衝突 | 拒否 |
| PLN-10 | symlink参照 | 拒否 |
| PLN-11 | argvとpath不一致 | 拒否 |
| PLN-12 | runtime不一致 | 拒否 |
| PLN-13 | blob不一致 | 拒否 |
| PLN-14 | 未知runner依存 | 拒否 |
| PLN-15 | runner依存循環 | 拒否 |
| PLN-16 | import循環 | 探索停止、別診断 |
| PLN-17 | 間接入力欠落 | closure未解決 |
| PLN-18 | 動的path未解決 | 正式許可なし |
| PLN-19 | package版未固定 | 正式許可なし |
| PLN-20 | 隔離未認定 | 正式許可なし |

## 残作業
Schema検証実行、意味検査器、独立台帳、依存辺manifestの機械契約、OS別隔離adapter、固定vector実装。今回は現行計画の構造を確認して候補Schemaを作成したが、20件のSchema検証・受入試験は未実行。既存計画、正式Schema/API/DDL、製品受入状態は非変更。
