export function setupPhysical(button, {request, snapshot}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '物理測定照合');
  dialog.innerHTML = '<header><strong>物理測定照合</strong><button data-close>閉じる</button></header>' +
    '<p>設定と測定値の条件を照合します。条件が異なる測定は比較を停止します。</p>' +
    '<label>条件・測定 JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>照合</button><p data-status role="status"></p><pre data-result></pre>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const scope = {snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,stage:'post_route',
    modeRef:'active',cornerRef:'slow',powerStateRef:'on',clockRef:'clk',netlistDigest:'sample-netlist',
    constraintDigest:'sample-sdc',libraryDigest:'sample-lib',parasiticDigest:'sample-rc',toolVersion:'sample-tool',
    metric:'Fmax',unit:'MHz'};
  $('[data-input]').value = JSON.stringify({kind:'measurement',expected:{...scope,operator:'min',value:800},
    observed:{...scope,value:750}}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '照合中…';
    try {
      const response = await request('/api/v1/physical-consistency?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '照合できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-result]').textContent = JSON.stringify(result.data.finding, null, 2);
      $('[data-status]').textContent = result.data.finding.status;
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-result]').textContent = ''; }
    }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-result]').textContent = ''; $('[data-status]').textContent = '再照合してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
