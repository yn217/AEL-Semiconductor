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
    validLines: Array.isArray(r.validLines) ? r.validLines.filter((l) => l && typeof l.path === 'string' && Number.isInteger(l.line)) : [],
  }));
}

export function renderValidityEvaluations(doc, result, onJump) {
  const make = (tag, text) => { const e = doc.createElement(tag); if (text !== undefined) e.textContent = text; return e; };
  const root = make('section');
  root.setAttribute('aria-label', '信号有効条件（候補・未採用）');
  const rows = validityRows(result);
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
    card.append(valid, data);
    if (row.reason) card.append(make('small', row.reason));
    root.append(card);
  }
  return root;
}
