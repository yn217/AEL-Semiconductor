// Explicit transaction keys and origins remain separate lanes.
export function renderLifecycle(doc, data) {
  const root = doc.createElement('section');
  const make = (tag, value) => { const el = doc.createElement(tag); el.textContent = value; return el; };
  for (const transaction of data.transactions || []) {
    const card = doc.createElement('article');
    card.append(make('strong', transaction.transactionKey.join(' / ') + ' · ' + transaction.origin),
      make('p', '状態: ' + transaction.state + (transaction.orderComplete ? '' : ' · 順序未確定')));
    const lane = doc.createElement('div');
    lane.className = 'lifecycle-lane';
    const detail = make('pre', '');
    for (const marker of transaction.markers) {
      const button = make('button', `${marker.orderKnown ? marker.order : '?'} · ${marker.stage}`);
      button.type = 'button';
      button.onclick = () => { detail.textContent = JSON.stringify({marker, findings:transaction.findings}, null, 2); };
      lane.append(button);
    }
    card.append(lane, detail);
    root.append(card);
  }
  if (data.invalidEvents?.length) root.append(make('pre', JSON.stringify(data.invalidEvents, null, 2)));
  return root;
}

export function setupLifecycle(button, { request, snapshot }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', 'Transaction 履歴');
  dialog.innerHTML = '<header><strong>Transaction 履歴</strong><button data-close>閉じる</button></header>' +
    '<p>明示されたキーと順序から候補タイムラインを表示します。期待と観測は別の行です。</p>' +
    '<label>イベント JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>表示</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const key = {instanceRef:'top.ip',channel:'aw',identityScope:'ID7',epoch:0,acceptOrdinal:1};
  $('[data-input]').value = JSON.stringify([
    {id:'a1',kind:'accept',origin:'observed',order:1,key},
    {id:'c1',kind:'complete',terminalKind:'success',origin:'observed',order:2,key}
  ], null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '取得中…';
    try {
      const response = await request('/api/v1/transaction-lifecycle?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '取得できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-host]').replaceChildren(renderLifecycle(document, result.data));
      $('[data-status]').textContent = '候補タイムライン';
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '再表示してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
