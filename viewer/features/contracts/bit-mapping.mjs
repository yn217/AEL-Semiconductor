export function renderMapping(doc, data) {
  const root = doc.createElement('section');
  const make = (tag, text) => { const e = doc.createElement(tag); e.textContent = text; return e; };
  const table = doc.createElement('table');
  const head = doc.createElement('tr');
  head.append(make('th', '対象ビット'), make('th', '対応元'));
  table.append(head);
  for (const bit of data.bits) {
    const row = doc.createElement('tr');
    const sources = bit.sources.map(s => Object.hasOwn(s, 'constant') ? '定数 ' + s.constant : `${s.endpoint}[${s.bit}]`);
    row.append(make('td', `${data.target}[${bit.targetBit}]`),
      make('td', sources.join(' / ') || '未解決'));
    table.append(row);
  }
  root.append(table);
  for (const finding of data.findings) root.append(make('p', `${finding.kind} · ${finding.endpoint} · ${finding.detail}`));
  return root;
}

export function setupMapping(button, { request, snapshot }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', 'ビット対応');
  dialog.innerHTML = '<header><strong>ビット対応</strong><button data-close>閉じる</button></header>' +
    '<p>宣言された区間の対応を対象ビットの範囲ごとに表示します。欠落と重複は診断に表示します。</p>' +
    '<label>対応 JSON<textarea data-input rows="9" cols="65"></textarea></label>' +
    '<button data-load>表示</button><button data-next disabled>次の範囲</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const input = $('[data-input]');
  input.value = JSON.stringify({widths:{a:4,b:8},target:'b',first:0,size:8,segments:[
    {sourceEndpointId:'a',targetEndpointId:'b',sourceLsbOffset:0,targetLsbOffset:0,length:4, direction:'reverse'},
    {sourceEndpointId:null,targetEndpointId:'b',sourceLsbOffset:0,targetLsbOffset:4,length:4,constant:0}
  ]}, null, 2);
  let active, next = null;
  async function load(first) {
    active?.abort(); const controller = new AbortController(); active = controller;
    try {
      const record = JSON.parse(input.value);
      if (first !== undefined) record.first = first;
      const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:JSON.stringify(record)});
      const response = await request('/api/v1/bit-mapping?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '取得できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-host]').replaceChildren(renderMapping(document, result.data));
      next = result.data.nextFirst;
      $('[data-next]').disabled = next === null;
      $('[data-status]').textContent = `幅 ${result.data.width} · 開始 ${result.data.first}`;
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  }
  $('[data-load]').onclick = () => load();
  $('[data-next]').onclick = () => { if (next !== null) load(next); };
  input.oninput = () => { active?.abort(); next = null; $('[data-next]').disabled = true; $('[data-host]').replaceChildren(); };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
