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
    rationale: r.rationaleConfirmed === false ? '根拠未確認 (unknown)' : String(r.rationale ?? ''),
    rationaleConfirmed: r.rationaleConfirmed !== false,
    sourceAnchorRefs: Array.isArray(r.sourceAnchorRefs) ? r.sourceAnchorRefs.map(String) : [],
    unresolvedRequirementRefs: Array.isArray(r.unresolvedRequirementRefs) ? r.unresolvedRequirementRefs.map(String) : [],
  }));
}

const LABEL = { current: '現行', superseded: '旧版', unknown: '版不明' };

export function renderDecisionRecords(doc, result) {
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
    const decision = make('p', row.decision); decision.setAttribute('data-field', 'decision');
    const rationale = make('p', row.rationale); rationale.setAttribute('data-field', 'rationale');
    const anchors = make('p', row.sourceAnchorRefs.length ? row.sourceAnchorRefs.join(', ') : '原文参照なし'); anchors.setAttribute('data-field', 'sourceAnchorRefs');
    card.append(decision, rationale, anchors);
    if (row.unresolvedRequirementRefs.length) card.append(make('small', '未解決の要求参照 · ' + row.unresolvedRequirementRefs.join(', ')));
    root.append(card);
  }
  const diags = Array.isArray(result?.diagnostics) ? result.diagnostics : [];
  for (const g of diags) root.append(make('small', `不正な判断 ${g?.id ?? '?'} · ${(Array.isArray(g?.errors) ? g.errors : []).join(' / ')}`));
  return root;
}
