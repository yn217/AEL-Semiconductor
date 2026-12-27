export function renderCompatibility(doc, record) {
  const root = doc.createElement('section');
  const make = (tag, text) => { const e = doc.createElement(tag); e.textContent = text; return e; };
  const report = record.report;
  root.append(make('strong', report.status + ' · ' + report.oldRelease.releaseId + ' → ' + report.newRelease.releaseId));
  for (const reason of report.reasons) root.append(make('p', reason));
  for (const [axis, changes] of Object.entries(report.axes)) {
    const card = doc.createElement('article');
    card.append(make('strong', axis));
    if (report.missingAxes.includes(axis)) card.append(make('p', '比較情報なし'));
    else if (!changes.length) card.append(make('p', '差分なし'));
    for (const change of changes) card.append(make('pre', JSON.stringify(change, null, 2)));
    root.append(card);
  }
  root.append(make('small', '記録 SHA: ' + record.reportDigest + ' · 承認待ち'));
  return root;
}

export function setupIpCompatibility(button, { request, snapshot }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', 'IP互換性');
  dialog.innerHTML = '<header><strong>IP互換性</strong><button data-close>閉じる</button></header>' +
    '<p>版を固定した公開インターフェースを比較します。比較結果は採用や自動置換を行いません。</p>' +
    '<label>旧版・新版 JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>比較</button><button data-save disabled>記録 JSON を保存</button>' +
    '<p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const base = {ipId:'fifo',releaseId:'A',ports:[{name:'din',direction:'input',width:8,type:'logic'}],
    parameters:[{name:'DEPTH',default:8,type:'int'}],domains:[{name:'core',kind:'clock',clock:'clk',reset:'rst_n'}]};
  $('[data-input]').value = JSON.stringify({old:base,new:{...base,releaseId:'B'}}, null, 2);
  let active, record;
  function clear() {
    record = null; $('[data-save]').disabled = true; $('[data-host]').replaceChildren();
  }
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller; clear();
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '比較中…';
    try {
      const response = await request('/api/v1/ip-compatibility?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '比較できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      record = result.data;
      $('[data-host]').replaceChildren(renderCompatibility(document, record));
      $('[data-save]').disabled = false;
      $('[data-status]').textContent = '候補比較結果';
    } catch (error) { if (!controller.signal.aborted) $('[data-status]').textContent = error.message; }
  };
  $('[data-save]').onclick = () => {
    if (!record) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], {type:'application/json'}));
    const link = document.createElement('a'); link.href = url; link.download = 'ip-compatibility.json'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  $('[data-input]').oninput = () => { active?.abort(); clear(); $('[data-status]').textContent = '再比較してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
