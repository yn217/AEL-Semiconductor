# 描画追加高速化仕様 v0.40（候補）
## Retained GPU / Instancing
静的geometryをGPU保持、pan/zoomはcamera更新。symbol mesh共有、位置/寸法/style/entity indexをinstance属性化。material/clip/layer単位batch、配線quadも対象。z-order、junction、bus幅、端子保持。dirty range統合とbufferSubData、同期GPU readback禁止、CPU picking優先。
## Tile / 事前コンパイル
Core索引時にbinary scene、bounds、空間索引、label、LOD、stable ID対応生成。manifestはsnapshot/profile/artifact/layout/compiler version/digest。tile境界clip、重複描画禁止、同じstable IDへ解決。変更前後boundsのtile無効化。atomic publish、破損/旧版再生成。正本と派生cache分離。ブラウザ永続保存既定禁止。
## SoA / Binary
x/y/w/h Float32、symbol/style Uint16、entity Uint32で24byte/instance。tile-local座標、正本精度保持。通常API JSON、大量scene/wave/tableのみbinary候補。独自typed array、Arrow、FlatBuffers、MessagePack比較。header magic/version/endian/length/alignment/snapshot/profile/digest、section offset/count/stride。境界・overflow・上限・digest検査、未知版拒否。正式形式はspike後。
## 波形pyramid
level0原データ、上位は隣接区間集約。first/last、transition count、first/last transition、has X/Z、既知数値min/max、短pulse存在保持。境界二重計数禁止、空区間とunknown区別、bus幅/signedness保持。表示専用、判定は原データ。疎波形はrun index比較。
## Prefetch / 並列化
直下階層、driver/load、隣接時間、次pageを低優先先読み。foreground優先、世代変更cancel、byte/time budget。WASM SIMDはbounds/距離/集約batch、JS比較。SharedArrayBufferはcross-origin isolationとAtomics所有権契約成立時のみ、Transferable fallback。WebGPU任意。
## 文字 / 品質 / GC
Glyph atlas/SDF/MSDF比較、日本語動的追加、font/DPR/theme依存cache。操作中非選択label/AA/解像度調整、停止後100〜200ms復帰候補。選択/異常/接続意味維持。毎frame配列/object生成、全要素map/filter、全buffer転送、文字測定を避けpool再利用。
## 追加目標
p95候補: Workbench800ms、cached図面200ms、階層50ms、100signal×500cycle波形200ms、hover/overlay16.7ms。120Hzで120fpsはstretch、idle描画0。v0.39既存基準維持、30回raw trace、cold/warm分離、失敗記録。正確性一致後baseline比較、CPU/GPU memory、転送byte、draw call、GC、compile時間記録。
## 優先度
S: retained/instancing/tile/事前compile/SoA/pyramid/GC。A: binary/部分更新/prefetch/atlas/WASM/SAB。B: GPU picking/WebGPU。実測効果なしなら不採用。外部editor互換未確認。正式API/schema変更なし、実装・実測未済。
