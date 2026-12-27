# 波形カーソルの描画

波形本体はCanvasに保持し、カーソルは独立したCSS要素で表示する。
ドラッグ中の入力は描画フレーム単位にまとめ、波形の再描画やCanvas全体の転送を行わない。
ポインター解除時は最終位置を反映する。tickはBigIntで計算する。

`node tests/wave_tick_position.mjs` と `node tests/wave_window.mjs` で座標計算を確認する。
実ブラウザでのフレーム時間とタッチ操作は別途測定が必要。
