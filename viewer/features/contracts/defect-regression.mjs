export function setupDefectRegression(button, {request, snapshot}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '不具合回帰証跡');
  dialog.innerHTML = '<header><strong>不具合回帰証跡</strong><button data-close>閉じる</button></header>' +
    '<p>修正前後の実行、再現ケース、修正根拠を版付きで照合します。合成例は実測として扱いません。</p>' +
    '<label>不具合・実行 JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>照合</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const current = {snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,ipReleaseRef:'fifo@2',instanceRef:'top.fifo'};
  const baseline = {...current,snapshotId:'previous-snapshot',ipReleaseRef:'fifo@1'};
  $('[data-input]').value = JSON.stringify({defect:{id:'D1'},current,baseline,
    occurrence:{id:'O1',defectRef:'D1',...baseline,origin:'synthetic',checkpointRef:'CP1',failureSignatureRef:'F1'},
    case:{id:'CASE1',revision:1},fix:{id:'FIX1',sourceRefs:['CHANGE1']},
    before:{runId:'R1',...baseline,status:'fail',caseRef:'CASE1',caseRevision:1,checkpointRef:'CP1',
      failureSignatureRef:'F1',manifestRef:'M1',logRef:'L1',provenance:'synthetic'},
    after:{runId:'R2',...current,status:'not_run',caseRef:'CASE1',caseRevision:1,checkpointRef:'CP1',
      fixRef:'FIX1'}}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:$('[data-input]').value});
    $('[data-status]').textContent = '照合中…';
    try {
      const response = await request('/api/v1/defect-regression?' + q,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '照合できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      const cards = [];
      for (const [label, value] of [['発生',result.data.occurrence], ['修正前',result.data.beforeRun],
        ['修正後',result.data.afterRun], ['判定根拠',result.data.link || result.data.reasons]]) {
        const card = document.createElement('article'), title = document.createElement('strong'), pre = document.createElement('pre');
        title.textContent = label; pre.textContent = JSON.stringify(value, null, 2); card.append(title, pre); cards.push(card);
      }
      $('[data-host]').replaceChildren(...cards);
      $('[data-status]').textContent = result.data.state + ' · 承認未実施';
    } catch(error) { if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); } }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '再照合してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
