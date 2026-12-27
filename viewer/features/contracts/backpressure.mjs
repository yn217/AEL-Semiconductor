export function renderPressure(doc, result) {
  const root = doc.createElement('section');
  const make = (tag, text) => { const e = doc.createElement(tag); e.textContent = text; return e; };
  for (const [key, label] of [['stalled','停止あり'], ['clear','停止なし']]) {
    const trace = result[key];
    const card = doc.createElement('article');
    card.append(make('strong', label + ' · ' + trace.status),
      make('p', '到達先: ' + (trace.endpoints.join(', ') || '未確定')));
    const list = doc.createElement('ol');
    for (const edge of trace.reached) {
      list.append(make('li', `${edge.from} → ${edge.to} · ${edge.kind} · ${edge.status}` +
        (edge.hold ? ` · 保持: ${edge.hold} ${edge.holdCondition || ''}` : '') +
        (edge.guardRef ? ` · ${edge.guardRef}` : '')));
    }
    card.append(list, make('p', '組合せループ候補: ' + JSON.stringify(trace.combinationalLoops)),
      make('p', '探索境界: ' + JSON.stringify(trace.boundary)));
    root.append(card);
  }
  return root;
}

export function setupPressure(button, { request, snapshot }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '背圧経路');
  dialog.innerHTML = '<header><strong>背圧経路</strong><button data-close>閉じる</button></header>' +
    '<p>依存辺とクロック領域を入力し、停止あり・なしの構造経路を比較します。実測因果は未判定です。</p>' +
    '<label>依存グラフ JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>比較</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  $('[data-input]').value = JSON.stringify({source:'out_ready', domains:{out_ready:'clk', full:'clk', in_ready:'clk'},
    edges:[{from:'out_ready',to:'full',kind:'capacity'}, {from:'full',to:'in_ready',kind:'comb'}]}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '探索中…';
    try {
      const response = await request('/api/v1/backpressure?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '探索できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-host]').replaceChildren(renderPressure(document, result.data));
      $('[data-status]').textContent = '候補経路';
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '再比較してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
