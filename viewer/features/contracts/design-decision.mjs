// Read-only view of EXT-101 design decision records (candidate, not adopted). Rows come from the Core read_records;
// decision, rationale and source anchors stay in separate elements and nothing here approves or edits.
export function decisionRows(result) {
  const rows = Array.isArray(result?.rows) ? result.rows : [];
  return rows.filter((r) => r && typeof r === 'object').map((r) => ({
    id: String(r.id ?? ''),
    revision: Number.isFinite(r.revision) ? r.revision : null,
    title: String(r.title ?? ''),
    version: r.version === 'current' ? 'current' : r.version === 'superseded' ? 'superseded' : 'unknown',
    decision: String(r.decision ?? 'undecided'),
    rationale: (r.rationaleKnown ?? r.rationaleConfirmed) === false ? '理由未確認 (unknown)' : String(r.rationale ?? ''),
    rationaleConfirmed: r.rationaleConfirmed === true,
    sourceAnchorRefs: Array.isArray(r.sourceAnchorRefs) ? r.sourceAnchorRefs.map(String) : [],
    unresolvedSourceAnchorRefs: Array.isArray(r.unresolvedSourceAnchorRefs) ? r.unresolvedSourceAnchorRefs.map(String) : [],
    owner: String(r.owner ?? ''), profileId: String(r.profileId ?? ''), componentRef: String(r.componentRef ?? ''),
    instancePath: r.instancePath == null ? null : String(r.instancePath), question: String(r.question ?? ''),
    alternatives: Array.isArray(r.alternatives) ? r.alternatives.filter(a => a && typeof a === 'object') : [],
    rejected: Array.isArray(r.rejected) ? r.rejected.filter(a => a && typeof a === 'object') : [],
    approval: String(r.approval ?? 'not_evaluated'),
    requirementRefs: Array.isArray(r.requirementRefs) ? r.requirementRefs.map(String) : [],
    supersedesRef: r.supersedesRef ?? null,
    unresolvedRequirementRefs: Array.isArray(r.unresolvedRequirementRefs) ? r.unresolvedRequirementRefs.map(String) : [],
  }));
}

const LABEL = { current: '現行', superseded: '旧版', unknown: '版不明' };
const APPROVAL = { not_evaluated: '未評価（候補・未採用）' };

export function renderDecisionRecords(doc, result, openAnchor = null) {
  const make = (tag, text) => { const e = doc.createElement(tag); if (text !== undefined) e.textContent = text; return e; };
  const root = make('section');
  root.setAttribute('aria-label', '設計判断（候補・未採用）');
  const rows = decisionRows(result);
  if (!rows.length) root.append(make('p', '設計判断はありません。'));
  for (const row of rows) {
    const card = make('article');
    card.setAttribute('data-decision-id', row.id);
    card.setAttribute('data-version', row.version);
    card.append(make('strong', `${row.id} r${row.revision ?? '?'} · ${LABEL[row.version]}`), make('p', row.title));
    if (row.componentRef || row.owner) card.append(make('p', `${row.componentRef} · ${row.owner}`));
    const scope = make('p', `適用 scope · ${row.profileId || '未指定'} / ${row.componentRef || '未指定'} / ${row.instancePath ?? '全体'}`); scope.setAttribute('data-field', 'scope');
    const approval = make('p', `承認状態 · ${APPROVAL[row.approval] ?? '未評価'}`); approval.setAttribute('data-field', 'approval');
    if (row.question) card.append(make('p', `設計上の問い · ${row.question}`));
    const decision = make('p', row.decision); decision.setAttribute('data-field', 'decision');
    const rationale = make('p', row.rationale); rationale.setAttribute('data-field', 'rationale');
    const anchors = make('p', row.sourceAnchorRefs.length ? row.sourceAnchorRefs.join(', ') : '原文参照なし'); anchors.setAttribute('data-field', 'sourceAnchorRefs');
    card.append(scope, approval, decision, rationale, anchors);
    for (const a of row.rejected) card.append(make('p', `却下案 · ${a.id} · ${a.reason || '却下理由なし'}`));
    if (row.alternatives.length) {
      const list = make('ul');
      for (const a of row.alternatives) list.append(make('li', `${a.id} · ${a.disposition} · ${a.description} · ${a.tradeoffs || '比較理由なし'}`));
      card.append(list);
    }
    if (row.requirementRefs.length) card.append(make('p', '要求参照 · ' + row.requirementRefs.join(', ')));
    if (row.supersedesRef) card.append(make('p', `前の判断 · ${row.supersedesRef.id} r${row.supersedesRef.revision}`));
    if (row.unresolvedSourceAnchorRefs.length) card.append(make('small', '未解決の原文参照 · ' + row.unresolvedSourceAnchorRefs.join(', ')));
    if (openAnchor) for (const id of row.sourceAnchorRefs.filter(id => !row.unresolvedSourceAnchorRefs.includes(id))) {
      const link = make('button', `原文を開く · ${id}`);
      link.type = 'button'; link.onclick = () => { root.closest('dialog')?.close(); openAnchor(id); };
      card.append(link);
    }
    if (row.unresolvedRequirementRefs.length) card.append(make('small', '未解決の要求参照 · ' + row.unresolvedRequirementRefs.join(', ')));
    root.append(card);
  }
  const diags = Array.isArray(result?.diagnostics) ? result.diagnostics : [];
  for (const g of diags) root.append(make('small', `不正な判断 ${g?.id ?? '?'} · ${(Array.isArray(g?.errors) ? g.errors : []).join(' / ')}`));
  return root;
}

export function setupDesignDecisions(button, { request, snapshot, jump, files = [] }) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', '設計判断');
  dialog.innerHTML = '<header><strong>設計判断</strong><button data-close>閉じる</button></header>' +
    '<p>候補JSONの選択案、代替案、理由、原文参照を表示します。承認状態は未評価です。</p>' +
    '<label>登録済みJSON <select data-artifact><option value="">直接入力</option></select></label>' +
    '<details data-input><summary>DesignDecision JSON を直接入力</summary><label>候補配列 <textarea data-records rows="6" cols="65">[]</textarea></label></details>' +
    '<button data-load>表示</button><p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  for (const file of files.filter(f => /\.json$/i.test(f.path || ''))) {
    const option = document.createElement('option'); option.value = file.id; option.textContent = file.path;
    $('[data-artifact]').append(option);
  }
  let active;
  async function load() {
    active?.abort();
    const controller = new AbortController(); active = controller;
    const query = new URLSearchParams({ profile: snapshot.profileId, snapshot: snapshot.snapshotId });
    const artifact = $('[data-artifact]').value;
    if (artifact) query.set('artifact', artifact);
    else query.set('records', $('[data-records]').value);
    $('[data-status]').textContent = '取得中…';
    try {
      const response = await request('/api/v1/design-decisions?' + query, { signal: controller.signal, headers: { 'X-SAEL-Session': snapshot.session || '' } });
      const result = await response.json();
      if (!response.ok) throw Error(result.message || '取得できませんでした');
      if (controller.signal.aborted) return;
      if (result.snapshotId !== snapshot.snapshotId || result.profileId !== snapshot.profileId) throw Error('版が変更されました');
      $('[data-status]').textContent = '';
      $('[data-host]').replaceChildren(renderDecisionRecords(document, result.data, jump));
      if ($('[data-records]').value.trim() !== '[]') $('[data-input]').open = false;
    } catch (error) {
      if (!controller.signal.aborted) { $('[data-status]').textContent = error.message; $('[data-host]').replaceChildren(); }
    }
  }
  $('[data-load]').onclick = load;
  const changed = () => { active?.abort(); $('[data-host]').replaceChildren(); $('[data-status]').textContent = '表示を更新してください。'; };
  $('[data-records]').oninput = changed;
  $('[data-artifact]').onchange = () => { $('[data-records]').disabled = Boolean($('[data-artifact]').value); changed(); };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => { active?.abort(); active = null; };
  button.onclick = () => { dialog.showModal(); load(); };
}
