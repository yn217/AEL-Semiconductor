// Renders Core-judged RAS comparison rows (docs/46 §9.4). Pure: no judgement here, unknown is shown as unknown.
const LABEL = { match: "一致", mismatch: "不一致", unknown: "unknown" };

export function rasRowsModel(result) {
  const section = (items) => items.map((it) => ({
    id: it.id ?? null, anchorRef: it.anchorRef ?? null, span: it.span ?? null,
    run: it.run, targetRef: it.targetRef, stale: !!it.stale,
    comparisonState: it.comparisonState ?? 'unknown', comparisonAnchorRefs: it.comparisonAnchorRefs ?? [],
    applicability: it.applicability ?? 'unknown', execution: it.execution ?? 'unknown',
    expectedClass: it.expectedClass ?? 'unknown',
    findings: it.findings.map((f) => ({code: f.code, id: f.id ?? null, anchorRef: f.anchorRef ?? null, span: f.span ?? null})),
    rows: it.rows.map((r) => ({ aspect: r.aspect, expected: r.expected ?? null, observed: r.observed ?? null,
      status: r.status, label: LABEL[r.status] ?? "unknown" })),
  }));
  return { controls: section(result.controls || []), injections: section(result.injections || []) };
}

function describeFinding(f) {
  const where = [f.anchorRef && `原文 ${f.anchorRef}`, f.span && `位置 ${JSON.stringify(f.span)}`].filter(Boolean);
  return [f.code, ...where].join(" ");
}

export function renderRasComparison(doc, host, result, onAnchor = () => {}, onSelect = () => {}) {
  const model = rasRowsModel(result);
  host.replaceChildren();
  let selectedTable = null;
  for (const [name, items] of [["control", model.controls], ["injection", model.injections]]) {
    const sec = doc.createElement("section");
    sec.dataset.rasSection = name;
    for (const it of items) {
      const table = doc.createElement("table");
      table.dataset.id = it.id ?? "";
      table.dataset.targetRef = it.targetRef ?? "";
      table.dataset.run = it.run ?? "";
      table.dataset.applicability = it.applicability;
      table.dataset.execution = it.execution;
      table.dataset.comparisonState = it.comparisonState;
      if (it.stale) table.dataset.stale = "true";
      const head = doc.createElement("thead"), summary = doc.createElement("tr"), title = doc.createElement("th");
      title.textContent = `${it.targetRef ?? '対象未判定'} · ${it.run ?? '実行記録なし'} · 適用性: ${it.applicability} · 実行証跡: ${it.execution} · 期待分類: ${it.expectedClass}${it.stale ? ' · 版違い' : ''}`;
      summary.append(title); head.append(summary); table.append(head);
      summary.onclick = () => {
        if (selectedTable) selectedTable.dataset.selected = "";
        selectedTable = table;
        table.dataset.selected = "true";
        onSelect({ id: it.id, run: it.run, targetRef: it.targetRef, stale: it.stale,
          anchorRef: it.stale ? null : it.anchorRef, span: it.stale ? null : it.span });
      };
      if (it.anchorRef) {
        const open = doc.createElement('button'); open.textContent = '原文 ' + it.anchorRef;
        open.disabled = it.stale;
        open.onclick = () => { if (!it.stale) onAnchor(it.anchorRef); };
        sec.append(open);
      }
      for (const r of it.rows) {
        const tr = doc.createElement("tr");
        tr.dataset.aspect = r.aspect;
        tr.dataset.status = r.status;
        const show = (v) => (v === null ? "未判定" : JSON.stringify(v));
        tr.textContent = `${r.aspect}: ${show(r.expected)} / ${show(r.observed)} ${r.label}`;
        table.append(tr);
      }
      for (const ref of it.comparisonAnchorRefs) {
        const open = doc.createElement('button'); open.textContent = '比較根拠 ' + ref;
        open.disabled = it.stale;
        open.onclick = () => { if (!it.stale) onAnchor(ref); };
        sec.append(open);
      }
      if (it.findings.length) {
        const note = doc.createElement("caption");
        note.dataset.findings = it.findings.map((f) => f.code).join(",");
        note.textContent = it.findings.map(describeFinding).join("; ");
        for (const finding of it.findings) {
          if (!finding.anchorRef) continue;
          const open = doc.createElement('button'); open.textContent = '原文 ' + finding.anchorRef;
          open.disabled = it.stale;
          open.onclick = () => { if (!it.stale) onAnchor(finding.anchorRef); };
          note.append(open);
        }
        table.append(note);
      }
      sec.append(table);
    }
    host.append(sec);
  }
}

export function acceptRasResponse(result, snapshot, profile) {
  if (!result || typeof result !== "object") return { ok: false, reason: "invalid" };
  if (result.snapshotId !== snapshot) return { ok: false, reason: "snapshot-mismatch" };
  if (profile != null && result.profileId !== profile) return { ok: false, reason: "profile-mismatch" };
  return { ok: true };
}

export function setupRasContract(button, { request, snapshot, currentSnapshot = () => snapshot.snapshotId, onAnchor = () => {} }) {
  const dialog = document.createElement("dialog");
  dialog.id = "ras-view";
  dialog.className = "decision-preview";
  dialog.setAttribute("aria-label", "RAS");
  dialog.innerHTML = "<header><strong>RAS</strong><button data-ras-reload>再読込</button><button data-close>閉じる</button></header>" +
    "<p role=\"status\" data-ras-status></p><div data-ras-body></div>";
  document.body.append(dialog);
  const status = dialog.querySelector("[data-ras-status]");
  const body = dialog.querySelector("[data-ras-body]");
  let active = null;
  const load = async () => {
    active?.abort();
    const controller = active = new AbortController();
    const asked = currentSnapshot();
    status.textContent = "取得中…";
    dialog.dataset.rasStale = "true";
    dialog.dataset.selectedId = "";
    dialog.dataset.selectedAnchor = "";
    dialog.dataset.selectedSpan = "";
    body.replaceChildren();
    try {
      const response = await request("/api/ras/" + asked, { signal: controller.signal });
      if (!response.ok) throw new Error(response.status === 409 ? "スナップショットを再読込してください" : "取得できません");
      const data = await response.json();
      if (controller.signal.aborted || asked !== currentSnapshot()) return;
      if (!acceptRasResponse(data, asked, snapshot.profileId).ok) throw new Error("版またはprofileが一致しない応答を破棄しました");
      dialog.dataset.rasVersion = data.snapshotId;
      dialog.dataset.rasStale = "false";
      status.textContent = data.status === "ok" ? "取得済み (profile " + data.profileId + ")" : "未判定: " + (data.reason || "");
      renderRasComparison(document, body, data, id => {
        if (asked !== currentSnapshot()) { status.textContent = '版が変わりました。再読込してください'; return; }
        dialog.close(); onAnchor(id);
      }, sel => {
        dialog.dataset.selectedId = sel.id ?? "";
        dialog.dataset.selectedAnchor = sel.anchorRef ?? "";
        dialog.dataset.selectedSpan = sel.span ? JSON.stringify(sel.span) : "";
      });
    } catch (error) {
      if (error.name !== "AbortError") { status.textContent = error.message; body.replaceChildren(); }
    }
  };
  dialog.querySelector("[data-close]").onclick = () => dialog.close();
  dialog.querySelector("[data-ras-reload]").onclick = load;
  button.onclick = () => { dialog.showModal(); load(); };
}
