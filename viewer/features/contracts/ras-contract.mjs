// Renders Core-judged RAS comparison rows (docs/46 §9.4). Pure: no judgement here, unknown is shown as unknown.
const LABEL = { match: "一致", mismatch: "不一致", unknown: "unknown" };

export function rasRowsModel(result) {
  const section = (items) => items.map((it) => ({
    run: it.run, targetRef: it.targetRef, stale: !!it.stale, findings: it.findings.map((f) => f.code),
    rows: it.rows.map((r) => ({ aspect: r.aspect, expected: r.expected ?? null, observed: r.observed ?? null,
      status: r.status, label: LABEL[r.status] ?? "unknown" })),
  }));
  return { controls: section(result.controls || []), injections: section(result.injections || []) };
}

export function renderRasComparison(doc, host, result) {
  const model = rasRowsModel(result);
  host.replaceChildren();
  for (const [name, items] of [["control", model.controls], ["injection", model.injections]]) {
    const sec = doc.createElement("section");
    sec.dataset.rasSection = name;
    for (const it of items) {
      const table = doc.createElement("table");
      table.dataset.targetRef = it.targetRef ?? "";
      if (it.stale) table.dataset.stale = "true";
      for (const r of it.rows) {
        const tr = doc.createElement("tr");
        tr.dataset.aspect = r.aspect;
        tr.dataset.status = r.status;
        tr.textContent = `${r.aspect}: ${JSON.stringify(r.expected)} / ${JSON.stringify(r.observed)} ${r.label}`;
        table.append(tr);
      }
      sec.append(table);
    }
    host.append(sec);
  }
}
