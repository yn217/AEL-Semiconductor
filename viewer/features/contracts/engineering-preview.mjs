export function setupEngineeringPreview(button, {request, snapshot}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '設計解析候補');
  dialog.innerHTML = '<header><strong>設計解析候補</strong><button data-close>閉じる</button></header>' +
    '<p>固定版の入力を使い、読み取り専用で候補を評価します。</p>' +
    '<label>解析 <select data-kind><option value="gap">検証漏れの反証</option>' +
    '<option value="reachability">到達性と有限閉包</option><option value="two_cycle">2サイクル組合せ</option>' +
    '<option value="ip_integration">IP統合契約</option><option value="checker">Checker観測</option>' +
    '<option value="stimulus">刺激と受付</option><option value="drain">Transaction残留</option>' +
    '<option value="policy">AIポリシー</option></select></label>' +
    '<label>入力 JSON<textarea data-input rows="12" cols="65"></textarea></label>' +
    '<button data-load>評価</button><p data-status role="status"></p><pre data-result></pre>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const templates = {
    gap:{obligation:{id:'OBL',requiredCheckpoints:[]},checkpoints:[],bound:10000},
    reachability:{task:{},expressions:{},models:{}},
    two_cycle:{scope:{planId:'PLAN',snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,catalogDigest:'DIGEST'},
      events:{},first:'A',second:'B',prefixes:[[]]},
    ip_integration:{binding:{snapshot:snapshot.snapshotId,profile:snapshot.profileId,producerRef:'P',consumerRef:'C'},endpoints:[]},
    checker:{case:{},checker:{},specification:{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId},binding:{}},
    stimulus:{plan:{},observations:[],manifest:{}},
    drain:{events:[],contract:{},window:{},testStatus:'not_run'},
    policy:{policy:{},providerId:'local',isLocal:true,sensitivity:'internal'}
  };
  function reset() {
    $('[data-input]').value = JSON.stringify(templates[$('[data-kind]').value], null, 2);
    $('[data-result]').textContent = '';
  }
  reset();
  let active;
  const changed = () => { active?.abort(); $('[data-result]').textContent = ''; $('[data-status]').textContent = '入力を確認してください。'; };
  $('[data-kind]').onchange = () => { changed(); reset(); };
  $('[data-input]').oninput = changed;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    try {
      const input = JSON.parse($('[data-input]').value);
      const record = {kind:$('[data-kind]').value,snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,input};
      const q = new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,records:JSON.stringify(record)});
      $('[data-status]').textContent = '評価中…';
      const response = await request('/api/v1/engineering-preview?' + q,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '評価できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-result]').textContent = JSON.stringify(result.data.result, null, 2);
      $('[data-status]').textContent = '候補評価結果';
    } catch(error) { if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-result]').textContent = ''; } }
  };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
