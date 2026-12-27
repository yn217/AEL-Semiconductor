export function setupPerformanceCompare(button, {request, snapshot}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '性能比較');
  dialog.innerHTML = '<header><strong>性能比較</strong><button data-close>閉じる</button></header>' +
    '<p>版固定の測定、負荷、観測窓を比較します。条件の根拠が不足する場合は未判定です。</p>' +
    '<label>比較入力 JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>比較</button><p data-status role="status"></p><pre data-result></pre>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const head = {schemaVersion:1,revision:1,lifecycle:'draft',owner:'example',profileId:snapshot.profileId,
    baseSnapshotId:snapshot.snapshotId,instancePath:['top'],sourceAnchorRefs:['ANCHOR-ID']};
  const q = {state:'known',value:'1'};
  const side = {metric:{...head,id:'M',title:'bandwidth',kind:'Metric',metricKind:'bandwidth',unit:'GB/s',
      eventStart:'accept',eventEnd:'response',aggregation:'mean',limit:q,comparison:'ge',scope:'port'},
    workload:{...head,id:'W',title:'workload',kind:'Workload',trafficPattern:'burst',requestSize:q,
      concurrency:q,backpressure:'none',workloadProfile:'steady'},
    window:{...head,id:'T',title:'window',kind:'MeasurementWindow',warmup:q,start:'a',end:'b',
      includeIncomplete:'exclude',clockRef:'CLK'},
    measurement:{...head,id:'X',title:'measurement',kind:'Measurement',metricRef:'M',sampleCount:'10',
      value:{state:'known',value:'2'},distribution:null,provenance:'executionEvidence'}};
  const scope = [snapshot.snapshotId,snapshot.profileId];
  $('[data-input]').value = JSON.stringify({a:side,b:side,scopeA:scope,scopeB:scope}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const params = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '比較中…';
    try {
      const response = await request('/api/v1/performance-compare?' + params,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '比較できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-status]').textContent = result.data.status;
      $('[data-result]').textContent = JSON.stringify(result.data, null, 2);
    } catch(error) { if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-result]').textContent = ''; } }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-result]').textContent = ''; $('[data-status]').textContent = '再比較してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
