export function setupEcoReview(button, {request, snapshot}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'decision-preview design-decision-preview';
  dialog.setAttribute('aria-label', 'ECO 再検証');
  dialog.innerHTML = '<header><strong>ECO 再検証</strong><button data-close>閉じる</button></header>' +
    '<p>保持された二つの版から影響と再検証候補を表示します。結果の存在は承認を意味しません。</p>' +
    '<label>基準 snapshot（空欄で直前版）<input data-base></label>' +
    '<button data-load>比較</button><button data-next disabled>次の範囲</button>' +
    '<p data-status role="status"></p><div data-host></div>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  let active, baseline, next = null;
  async function load(start, base) {
    active?.abort(); const controller = new AbortController(); active = controller;
    const q = new URLSearchParams({snapshot:snapshot.snapshotId,start:String(start),view:'eco'});
    if (base) q.set('baseline', base);
    $('[data-status]').textContent = '比較中…';
    $('[data-next]').disabled = true;
    try {
      const response = await request('/api/v1/change-impact?' + q, {signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session || ''}});
      const page = await response.json();
      if (!response.ok) throw Error(page.message || '比較できませんでした');
      if (controller.signal.aborted) return;
      if (page.snapshotId !== snapshot.snapshotId || page.profileId !== snapshot.profileId ||
          (base && page.baselineSnapshotId !== base)) throw Error('比較版が変更されました');
      baseline = page.baselineSnapshotId; next = page.next;
      const cards = [];
      for (const [name, items] of Object.entries(page.data)) {
        const card = document.createElement('article'), title = document.createElement('strong');
        title.textContent = name + ' · ' + page.totals[name]; card.append(title);
        for (const item of items) {
          const detail = document.createElement('pre');
          detail.textContent = typeof item === 'string' ? item : JSON.stringify(item, null, 2);
          card.append(detail);
        }
        cards.push(card);
      }
      $('[data-host]').replaceChildren(...cards);
      $('[data-status]').textContent = `${baseline} → ${page.snapshotId} · offset ${page.start}`;
      $('[data-next]').disabled = next === null;
    } catch (error) { if (!controller.signal.aborted) $('[data-status]').textContent = error.message; }
  }
  $('[data-load]').onclick = () => load(0, $('[data-base]').value.trim());
  $('[data-next]').onclick = () => { if (next !== null) load(next, baseline); };
  $('[data-base]').oninput = () => { active?.abort(); next = null; $('[data-next]').disabled = true; $('[data-host]').replaceChildren(); };
  $('[data-close]').onclick = () => dialog.close();
  dialog.onclose = () => active?.abort();
  button.onclick = () => dialog.showModal();
}
