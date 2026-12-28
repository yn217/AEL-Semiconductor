// Read-only view of EXT-112 signal validity evaluations (candidate, not adopted). The valid condition (with its RTL
// line) and the data observation/bit range are separate elements; missing observation is shown as unobserved, never 0.
const VALIDITY = { valid: '有効', invalid: '無効', unknown: '不明' };
const OBSERVATION = { known: '既知値', contains_x: 'Xを含む', contains_z: 'Zを含む', mixed_xz: 'X/Z混在', missing: '未観測' };
const STATUS = ['pass', 'fail', 'not_applicable', 'unknown', 'not_run', 'stale'];

export function validityRows(result) {
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  return rows.filter((r) => r && typeof r === 'object').map((r) => ({
    contractRef: String(r.contractRef ?? ''),
    obligationRef: String(r.obligationRef ?? ''),
    validity: Object.hasOwn(VALIDITY, r.validity) ? r.validity : 'unknown',
    observation: Object.hasOwn(OBSERVATION, r.observation) ? r.observation : 'missing',
    ranges: Array.isArray(r.comparedBitRanges) ? r.comparedBitRanges.filter((x) => Array.isArray(x) && x.length === 2) : [],
    status: STATUS.includes(r.status) ? r.status : 'unknown',
    reason: String(r.reason ?? ''),
    kind: String(r.obligationKind ?? ''),
    expected: typeof r.expected === 'string' ? r.expected : null,
    observed: typeof r.observed === 'string' ? r.observed : null,
    validLines: Array.isArray(r.validLines) ? r.validLines.filter((l) => l && typeof l.path === 'string' && Number.isInteger(l.line)) : [],
  }));
}

export function renderValidityEvaluations(doc, result, onJump) {
  const make = (tag, text) => { const e = doc.createElement(tag); if (text !== undefined) e.textContent = text; return e; };
  const root = make('section');
  root.setAttribute('aria-label', '信号有効条件（候補・未採用）');
  const rows = validityRows(result);
  if (typeof result?.aggregate === 'string') root.append(make('p', `集約: ${result.aggregate}`));
  if (!rows.length) root.append(make('p', '評価結果はありません。'));
  for (const row of rows) {
    const card = make('article');
    card.setAttribute('data-obligation', row.obligationRef);
    card.setAttribute('data-status', row.status);
    card.append(make('strong', `${row.contractRef} / ${row.obligationRef} · ${row.status}`));
    const valid = make('div'); valid.setAttribute('data-field', 'validCondition');
    valid.append(make('span', `valid条件: ${VALIDITY[row.validity]}`));
    if (!row.validLines.length) valid.append(make('small', 'RTL行未特定'));
    for (const l of row.validLines) {
      const btn = make('button', `${l.path}:${l.line}`);
      btn.setAttribute('type', 'button');
      btn.setAttribute('data-jump-path', l.path);
      btn.setAttribute('data-jump-line', String(l.line));
      btn.onclick = () => { if (typeof onJump === 'function') onJump(l.path, l.line); };
      valid.append(btn);
    }
    const data = make('div'); data.setAttribute('data-field', 'dataObservation');
    data.setAttribute('data-observation', row.observation);
    data.append(make('span', `データ: ${OBSERVATION[row.observation]}`),
      make('small', row.ranges.length ? 'bit ' + row.ranges.map(([m, l]) => `[${m}:${l}]`).join(',') : '範囲なし'));
    const obligation = make('div'); obligation.setAttribute('data-field', 'obligation');
    obligation.append(make('span', `期待: ${row.expected ?? '—'}`), make('span', `実測: ${row.observed ?? '未観測'}`),
      make('span', `mask: ${row.ranges.map(([m, l]) => `[${m}:${l}]`).join(',') || '除外'}`),
      make('span', `義務: ${row.kind || '—'}`));
    card.append(valid, data, obligation);
    if (row.reason) card.append(make('small', row.reason));
    root.append(card);
  }
  return root;
}

export function setupSignalValidity(button, { request, snapshot, jump }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '信号有効条件');
  dialog.innerHTML = '<header><strong>信号有効条件</strong><button data-close>閉じる</button></header>' +
    '<p>登録済み Anchor ID を sourceAnchorRefs に指定してください。読み取り専用の候補評価です。</p>' +
    '<label>契約・観測 JSON<textarea data-input rows="10" cols="65"></textarea></label>' +
    '<button data-load>評価</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  const refs = ['ANCHOR-ID'];
  $('[data-input]').value = JSON.stringify({width:8, contract:{id:'SV-1', revision:1, profileId:snapshot.profileId,
    observableRef:'rd_data', domainRef:'clk', phase:'post', bitRanges:[[7,0]],
    validPredicate:{signal:'rd_valid', equals:'1'}, sourceAnchorRefs:refs,
    obligations:[{id:'value',kind:'value',guard:null,expectation:{kind:'literal',value:'00000000'},sourceAnchorRefs:refs}]},
    samples:[{eventRef:'sample-1',signals:{rd_valid:'1'}}]}, null, 2);
  let active;
  $('[data-load]').onclick = async () => {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({profile:snapshot.profileId, snapshot:snapshot.snapshotId, records:$('[data-input]').value});
    $('[data-status]').textContent = '評価中…';
    try {
      const response = await request('/api/v1/signal-validity?' + q, {signal:controller.signal, headers:{'X-SAEL-Session':snapshot.session || ''}});
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '評価できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-host]').replaceChildren(renderValidityEvaluations(document, result.data, jump));
      $('[data-status]').textContent = result.data.truncated ? '表示上限に達しました。' : '候補評価結果';
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  };
  $('[data-input]').oninput = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '再評価してください。'; };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
