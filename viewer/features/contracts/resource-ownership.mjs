// Read-only candidate ledger. Events are supplied explicitly and never inferred from RTL.
export function setupOwnership(button, { request, snapshot }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '資源所有権');
  dialog.innerHTML = '<header><strong>資源所有権</strong><button data-close>閉じる</button></header>' +
    '<p>候補契約と同一クロックのイベントを入力して、資源ごとの取得・解放を追跡します。</p>' +
    '<label>契約・イベント JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>台帳を評価</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const contract = {id:'OWN-1', revision:1, profileId:snapshot.profileId, resourceRef:'entry',
    coordinateAxes:['index'], capacity:1, mode:'exclusive', acquireRule:'explicit acquire',
    releaseRule:'matching allocation', reusePolicy:'pre_free_only', resetPolicy:'reset prefix',
    sourceAnchorRefs:['ANCHOR-ID']};
  $('[data-input]').value = JSON.stringify({contract, instance:'instance-1', coordinates:{index:0},
    basis:{kind:'reset_prefix',ref:'reset-0'}, edges:[
      {time:1,domain:'clk',operations:[{kind:'acquire',owner:'A',eventRef:'e1',evidenceRef:'ANCHOR-ID'}]},
      {time:2,domain:'clk',operations:[{kind:'release',owner:'A',allocationKey:[['instance-1','entry',[0]],0,1],
        eventRef:'e2',evidenceRef:'ANCHOR-ID'}]}]}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '評価中…';
    try {
      const response = await request('/api/v1/resource-ownership?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '評価できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      const cards = result.data.rows.map(row => {
        const card = document.createElement('article');
        const title = document.createElement('strong');
        title.textContent = `${row.domain || ''} / ${row.time} · ${row.status}`;
        const detail = document.createElement('pre');
        detail.textContent = JSON.stringify({operations:row.operations, holders:row.ledger.holders,
          usedUnits:row.ledger.usedUnits, allocationKey:row.ledger.allocationKey, reason:row.reason}, null, 2);
        card.append(title, detail); return card;
      });
      $('[data-host]').replaceChildren(...cards);
      $('[data-status]').textContent = `${result.data.status} · ${JSON.stringify(result.data.resourceKey)} ${result.data.reason || ''}`;
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '再評価してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
