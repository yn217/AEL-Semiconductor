# 描画高速化詳細 v0.39（候補）

## 原文のランダム移動

Core は256行の疎な索引に加え、繰り返し参照されるブロックの行位置と小さな原文を共有LRUに保持する。全ファイル合計8 MiB、最大1024ブロックに制限し、大きな行は疎な索引へ戻す。キャッシュ利用時も前後でファイル版を確認する。

複数ブロックにまたがる表示窓も、再参照時は版と内容ハッシュを照合してキャッシュから組み立てる。初回は通常の読み取りを使い、参照履歴は2048ブロックに制限する。長行の関連列表示は、同じ対象を含む表示窓の移動で中断しない。

`python -B tests/source_line_jump_scale.py` は10万行の合成RTLに対する1000回の移動を比較する。HTTP・ブラウザ・索引作成時間は測定対象外。初回ブロック構築の影響も含む。
## 1. 範囲
27/75/95/96を補完。既存p95初期1500ms、選択150ms、非cache10k行open500msを維持。追加目標は未測定。
## 2. Renderer
Reactはshellと操作、primitiveをReact component化しない。RendererAdapter={mount,setScene,applyPatch,setViewport,setOverlay,pick,resize,dispose}。図面/graphはWebGL2候補、波形はCanvas2D/WebGL2比較、小図/印刷SVG、表/文書DOM仮想化、RTL Monaco。WebGPU任意。GPU喪失時Canvas2D縮退または明示診断。正本・判定はCore。
## 3. データ経路
版固定manifest→可視階層/chunk→Worker decode/空間index/geometry→Transferable typed arrays→Renderer。全階層・全波形・全候補初期転送禁止。OffscreenCanvasはfeature detect、main fallback。GPU静的geometryとoverlay分離。配線segmentはquad化しlineWidth依存回避。文字atlasと可視label、編集/選択DOM補助。GPU tile-local float32、正本座標精度維持。
## 4. 差分更新
rAF入力集約、dirty時のみ描画。pan/zoomはcamera、hover/selectionはoverlay、geometry変更は影響chunkのみ。layoutDigest不変。selection token/generationで旧応答破棄。cache key=[snapshot,profile,artifactDigest,layoutDigest,rendererVersion,chunkId,LOD,theme/DPR依存時]。LRU、byte budget、visible pin、dispose時解放。候補CPU/GPU各128MiB per pane、全pane各256MiB。超過は縮退・診断。永続保存既定禁止。
## 5. 可視範囲と精度
階層単位＋空間index、viewport+overscan、segment clip。低zoom非選択label/装飾抑制、選択/異常維持。接続・bus幅・配置変更禁止。bundleは承認済み元図のみ。hit testはscreen toleranceをworld換算しsegment距離/z-orderでstable ID選択。波形は可視signal/time、transition run圧縮、binary search、pixel bucketの遷移有無/min/max/X/Z保持。短pulseを消さず密集表示、zoomで正確なedge復元。整数tick/BigInt、描画はviewport相対値。異domain共通cycle化禁止。表は行列仮想化、固定header、Core sort/filter。文書block仮想化とanchor維持。LODは証跡判定に使わない。
## 6. 性能目標候補
96標準環境、1920x1080 DPR1、60Hz。cached図面/波形初期p95<=1000ms、操作中frame interval p95<=16.7ms、p99<=33.4ms、overlay p95<=50ms、対向pane<=150ms、入力から正しい描画p95<=50ms。30回、cold/warm別、rAF timestamp差、idle除外。長task>50ms、CPU/GPU推定byte、DOM数、draw call、転送byte、失敗/timeout、GPU/driver/DPR/refresh rate記録。GPU時間未取得null。失敗は合格不可。
## 7. Fixture
D1 1000 instance/5000 net/20000 segment、D2 10000/50000/200000（階層全体）。T1 100 signal×500 cycle、T2 1000×100000、疎/密別。V1 100万候補×20列、R1 100万RTL行project/10k行file。seed/digestと可視primitive数記録。合成と実IP別。正確性照合後性能測定、Playwrightとraw trace、30回nearest rank。GPU喪失、resize、DPR、theme、旧snapshot、連続選択、eviction、100回pane開閉後解放を検査。
## 8. 実装順
P0 仮想化/token/計測/dirty更新。P1 Canvas2D/WebGL2比較、Worker/chunk/index/LOD。P2 GPU最適化/外部adapter。既存Diagram Harness/Timing Chart EditorのAPI互換未確認、再実装前に調査。正式schema/API変更なし。実装・実測未済。

## v0.40 追加描画高速化
[詳細仕様](rendering-advanced-optimization-contract.md)。候補仕様・未実測。
