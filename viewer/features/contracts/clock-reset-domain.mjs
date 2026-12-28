// Presentation helpers for the Core domain matrix (docs/40 §8.4). No judgement here: relation and findings come from the Core.
export function matrixRows(matrix) {
  const cells = Array.isArray(matrix?.cells) ? matrix.cells : [];
  return cells.map((c) => ({ key: `${c.source}->${c.dest}`, source: c.source, dest: c.dest, relation: c.relation || 'unknown', crossingIds: c.crossingIds || [], codes: c.findingCodes || [] }));
}

export function crossingsOfCell(matrix, key) {
  const [source, dest] = String(key).split('->');
  return (matrix?.crossings || []).filter((c) => c.sourceClock === source && c.destClock === dest);
}

// Targets in the order circuit, declaration, source, evidence; an undeclared link stays unlinked (null).
export function linkTargets(crossing) {
  const links = crossing?.links || {};
  return ['circuit', 'declaration', 'source', 'evidence'].map((kind) => ({ kind, ref: typeof links[kind] === 'string' && links[kind] ? links[kind] : null }));
}

// Cycles of different domains are never merged into one position.
export function sameCycleScope(a, b) {
  return !!(a?.domain && b?.domain && a.domain === b.domain && a?.clock && b?.clock && a.clock === b.clock);
}

const UNDECIDED = '未判定';
const shown = (v) => (v === null || v === undefined || v === 'unknown' ? UNDECIDED :
  typeof v === 'object' ? JSON.stringify(v) : String(v));
const LINK_LABEL = { circuit: '同期回路', declaration: '宣言元', source: '原文', evidence: '証跡' };

export function acceptClockResetResponse(result, snapshot, profile) {
  if (!result || typeof result !== 'object' || !Array.isArray(result.cells) || !Array.isArray(result.crossings)) return { ok: false, reason: 'invalid' };
  if (result.snapshotId !== snapshot) return { ok: false, reason: 'snapshot-mismatch' };
  if (profile && result.profileId !== profile) return { ok: false, reason: 'profile-mismatch' };
  return { ok: true };
}

function linkButtons(doc, crossing, jump, stale) {
  const wrap = doc.createElement('span');
  for (const { kind, ref } of linkTargets(crossing)) {
    const b = doc.createElement('button');
    b.dataset.link = kind;
    b.dataset.ref = ref || '';
    b.textContent = ref ? `${LINK_LABEL[kind]}: ${ref}` : `${LINK_LABEL[kind]}: 未リンク`;
    b.disabled = !ref || stale;
    b.onclick = () => { if (ref && !stale) jump(kind, ref, crossing.id); };
    wrap.append(b);
  }
  return wrap;
}

// Each crossing shows its source and destination cycle separately; no shared cycle axis is offered.
function crossingRow(doc, crossing, jump, stale) {
  const tr = doc.createElement('div');
  tr.dataset.row = 'crossing';
  tr.dataset.id = crossing.id;
  tr.dataset.sharedCycle = String(sameCycleScope({ clock: crossing.sourceClock, domain: crossing.sourceDomain },
    { clock: crossing.destClock, domain: crossing.destDomain }));
  tr.textContent = `crossing ${crossing.id}: 送信cycle(${shown(crossing.sourceClock)}) / 受信cycle(${shown(crossing.destClock)}) 種別=${shown(crossing.transferKind)} 同期=${shown(crossing.syncMethod)} stages=${shown(crossing.stages)} 関係=${shown(crossing.relation)}`;
  tr.append(linkButtons(doc, crossing, jump, stale));
  return tr;
}

export function renderClockResetAnalysis(doc,host,result){
  host.replaceChildren()
  const add=(tag,text,parent=host)=>{const e=doc.createElement(tag);e.textContent=text;parent.append(e);return e}
  if(result?.status!=='candidate'){add('p','未判定: '+shown(result?.reason));return}
  add('p',`mode ${result.mode} · 仕様候補の分析 · RTL/実行証跡は未照合 · 安全性未証明`)
  for(const r of result.relations||[])add('p',`${r.a} ↔ ${r.b} · ${shown(r.relation)}`+
    ((r.diagnostics||[]).length?' · '+r.diagnostics.map(d=>d.message||d.code).join(' / '):''))
  for(const r of result.resets||[])add('p',`Reset ${shown(r.signalRef)} · 解除 ${shown(r.completion)}`+
    ((r.diagnostics||[]).length?' · '+r.diagnostics.map(d=>d.message||d.code).join(' / '):''))
  for(const c of result.crossings||[]){
    const detail=add('details','')
    add('summary',`Crossing ${c.id} · 分類 ${shown(c.category)}`,detail)
    add('pre',JSON.stringify(c,null,2),detail)
  }
  if(result.diagnostics?.length)add('pre',JSON.stringify(result.diagnostics,null,2))
}

export function renderResetScenario(doc,host,scenario){
  host.replaceChildren()
  const p=doc.createElement('p')
  p.textContent=scenario?.status==='hypothetical' ?
    `仮定した条件 · ${scenario.target} · 解除 ${shown(scenario.completion)} · qualifying edge ${shown(scenario.qualifyingEdge)} · 選択対象のみ` :
    '仮定の評価は未判定: '+shown(scenario?.reason)
  host.append(p)
  for(const d of scenario?.diagnostics||[]){const n=doc.createElement('p');n.textContent=d.message||d.code;host.append(n)}
}

export function renderClockResetDomain(doc, host, view, { current, select = () => {}, jump = () => {} } = {}) {
  host.replaceChildren();
  const stale = !view || view.snapshotId !== current;
  const sec = doc.createElement('section');
  sec.dataset.matrix = 'domain';
  const detail = doc.createElement('section');
  detail.dataset.crossings = 'selected';
  const rows = matrixRows(view);
  for (const row of rows) {
    const cell = doc.createElement('div');
    cell.dataset.row = 'cell';
    cell.dataset.key = row.key;
    cell.dataset.relation = row.relation;
    cell.textContent = `${row.source} → ${row.dest}: ${shown(row.relation)} crossing ${row.crossingIds.length}件${row.codes.length ? ' ' + row.codes.join(',') : ''}`;
    const open = doc.createElement('button');
    open.dataset.select = row.key;
    open.textContent = '選択';
    open.disabled = stale;
    open.onclick = () => {
      host.dataset.selected = row.key;
      detail.dataset.cell = row.key;
      detail.replaceChildren();
      if (stale) return;
      const cell=view.cells.find(c=>c.source===row.source&&c.dest===row.dest)
      for(const relation of cell?.relationEvidence||[]){
        const entry=doc.createElement('div')
        entry.textContent=`${relation.id} · mode ${shown(relation.mode)} · ${shown(relation.relation)} · ${shown(relation.reviewState)}`
        for(const anchor of relation.anchors||[]){
          const link=doc.createElement('button');link.textContent='関係の原文: '+anchor
          link.onclick=()=>jump('source',anchor,relation.id);entry.append(link)
        }
        detail.append(entry)
      }
      for (const c of crossingsOfCell(view, row.key)) detail.append(crossingRow(doc, c, jump, stale));
      select(row.key);
    };
    cell.append(open);
    sec.append(cell);
  }
  host.append(sec);
  host.append(detail);
  if(view?.resets?.length){
    const resets=doc.createElement('section');resets.dataset.resets='true'
    const title=doc.createElement('h4');title.textContent='Reset domain';resets.append(title)
    for(const r of view.resets){
      const entry=doc.createElement('div');entry.dataset.reset=r.id
      entry.textContent=`${r.id} · ${shown(r.signalRef)} · ${shown(r.reviewState)} · 極性 ${shown(r.polarity)} · `+
        `assert ${shown(r.assertion)} · release ${shown(r.deassertion)} · 対象clock ${r.targetClockRefs?.map(shown).join(', ')||UNDECIDED} · `+
        `同期段数 ${shown(r.syncStages)} · 最小幅 ${shown(r.minWidth)} · 解除条件 ${shown(r.releaseCondition)}`
      if(r.unresolvedClockRefs?.length){
        const note=doc.createElement('p');note.textContent='clock 宣言未解決: '+r.unresolvedClockRefs.join(', ');entry.append(note)
      }
      for(const anchor of r.anchors||[]){
        const link=doc.createElement('button');link.textContent='Reset 原文: '+anchor;link.disabled=stale
        link.onclick=()=>{if(!stale)jump('source',anchor,r.id)};entry.append(link)
      }
      resets.append(entry)
    }
    host.append(resets)
  }
  const un = (view && view.unassigned) || [];
  if (un.length) {
    const box = doc.createElement('section');
    box.dataset.unassigned = 'true';
    for (const c of un) box.append(crossingRow(doc, c, jump, stale));
    host.append(box);
  }
  for (const f of (view && view.findings) || []) {
    const note = doc.createElement('div');
    note.dataset.finding = f.code;
    note.textContent = `${f.code} ${f.id ?? ''}: ${f.detail}`;
    host.append(note);
  }
}

export function setupClockResetDomain(button, { request, snapshot, currentSnapshot = () => snapshot.snapshotId, jump }) {
  const dialog = document.createElement('dialog');
  dialog.id = 'clock-reset-domain-view';
  dialog.className = 'decision-preview';
  dialog.setAttribute('aria-label', 'クロックドメイン');
  dialog.innerHTML = '<header><strong>クロックドメイン</strong><button data-crd-reload>再読込</button><button data-close>閉じる</button></header>' +
    '<p role="status" data-crd-status></p><div data-crd-body></div>'+
    '<section><h4>モード別 clock/reset 検査</h4><label>mode <select data-crd-mode></select></label> '+
    '<button data-crd-analyze disabled>仕様候補を検査</button><div data-crd-analysis role="status"></div>'+
    '<h4>Reset 解除の仮定を検査</h4><p>解除後の対象 clock と qualifying edge 数を仮定します。実測値は変更されません。</p>'+
    '<label>対象 <select data-crd-target></select></label> <label>解除後の clock <select data-crd-state>'+
    '<option value="unknown">未判定</option><option value="stopped">停止</option><option value="running">動作</option></select></label> '+
    '<label>解除後の有効 edge 数 <input data-crd-edges type="number" min="0" max="1000000000" step="1"></label> '+
    '<button data-crd-scenario disabled>仮定を評価</button><div data-crd-scenario-result role="status"></div></section>';
  document.body.append(dialog);
  const status = dialog.querySelector('[data-crd-status]');
  const body = dialog.querySelector('[data-crd-body]');
  const mode = dialog.querySelector('[data-crd-mode]');
  const analyze = dialog.querySelector('[data-crd-analyze]');
  const analysis = dialog.querySelector('[data-crd-analysis]');
  const target = dialog.querySelector('[data-crd-target]');
  const state = dialog.querySelector('[data-crd-state]');
  const edges = dialog.querySelector('[data-crd-edges]');
  const scenarioButton = dialog.querySelector('[data-crd-scenario]');
  const scenarioResult = dialog.querySelector('[data-crd-scenario-result]');
  let active = null;
  const load = async () => {
    active?.abort();
    const controller = active = new AbortController();
    const asked = currentSnapshot();
    mode.replaceChildren();analyze.disabled=true;analysis.replaceChildren();
    target.replaceChildren();scenarioButton.disabled=true;scenarioResult.replaceChildren();
    status.textContent = '取得中…';
    dialog.dataset.crdStale = 'true';
    try {
      const response = await request('/api/clock-reset-domain/' + asked, { signal: controller.signal });
      if (!response.ok) throw new Error(response.status === 409 ? 'スナップショットを再読込してください' : '取得できません');
      const data = await response.json();
      if (controller.signal.aborted || asked !== currentSnapshot()) return;
      if (!acceptClockResetResponse(data, asked, snapshot.profileId).ok) throw new Error('版が一致しない応答を破棄しました');
      dialog.dataset.crdVersion = data.snapshotId;
      dialog.dataset.crdStale = 'false';
      status.textContent = data.status === 'ok' ? '取得済み (profile ' + data.profileId + ')' : '未判定: ' + (data.reason || '');
      for(const m of data.declaredModes||[])mode.add(new Option(m,m));
      analyze.disabled=!mode.options.length;
      for(const r of data.resets||[])for(const c of r.targetClockRefs||[])
        target.add(new Option(r.id+' · '+c,JSON.stringify([r.id,c])));
      scenarioButton.disabled=!mode.options.length||!target.options.length;
      renderClockResetDomain(document, body, data, {
        current: asked,
        select: (key) => {
          if (asked !== currentSnapshot()) { status.textContent = '版が変わりました。再読込してください'; return; }
          dialog.dataset.crdSelected = key;
        },
        jump: (kind, ref, id) => {
          if (asked !== currentSnapshot()) { status.textContent = '版が変わりました。再読込してください'; return; }
          dialog.dataset.crdJump = `${kind}:${ref}`; jump?.(kind, ref, id);
        }
      });
    } catch (error) {
      if (error.name !== 'AbortError') { status.textContent = error.message; body.replaceChildren(); }
    }
  };
  const clearScenario=()=>{scenarioResult.replaceChildren()};
  mode.onchange=()=>{analysis.replaceChildren();clearScenario()};
  target.onchange=state.onchange=edges.oninput=clearScenario;
  scenarioButton.onclick=async()=>{
    const asked=currentSnapshot(),selected=mode.value,chosen=target.value,clockState=state.value,count=edges.value,controller=active;
    if(!selected||!chosen||dialog.dataset.crdVersion!==asked||!controller)return;
    if(count!==''&&(!/^[0-9]+$/.test(count)||Number(count)>1000000000||clockState==='stopped'&&Number(count)!==0)){
      scenarioResult.textContent='停止中の仮定では edge 数を 0 または未指定にしてください。';return;
    }
    const [reset,clock]=JSON.parse(chosen),params=new URLSearchParams({mode:selected,reset,target:clock,state:clockState});
    if(count!=='')params.set('edges',count);
    scenarioButton.disabled=true;scenarioResult.textContent='評価中…';
    try{
      const response=await request('/api/clock-reset-analysis/'+asked+'?'+params,{signal:controller.signal});
      if(!response.ok)throw new Error('仮定の評価を取得できません');
      const data=await response.json();
      if(controller.signal.aborted||asked!==currentSnapshot()||selected!==mode.value||chosen!==target.value||
          clockState!==state.value||count!==edges.value)return;
      if(data.snapshotId!==asked||data.profileId!==snapshot.profileId)throw new Error('版が一致しない応答を破棄しました');
      renderResetScenario(document,scenarioResult,data.scenario);
    }catch(error){if(error.name!=='AbortError')scenarioResult.textContent=error.message}
    finally{if(!controller.signal.aborted)scenarioButton.disabled=!mode.value||!target.value}
  };
  analyze.onclick=async()=>{
    const asked=currentSnapshot(),selected=mode.value,controller=active;
    if(!selected||dialog.dataset.crdVersion!==asked||!controller)return;
    analyze.disabled=true;analysis.textContent='検査中…';
    try{
      const response=await request('/api/clock-reset-analysis/'+asked+'?mode='+encodeURIComponent(selected),{signal:controller.signal});
      if(!response.ok)throw new Error('検査結果を取得できません');
      const data=await response.json();
      if(controller.signal.aborted||asked!==currentSnapshot()||selected!==mode.value)return;
      if(data.snapshotId!==asked||data.profileId!==snapshot.profileId)throw new Error('版が一致しない応答を破棄しました');
      renderClockResetAnalysis(document,analysis,data);
    }catch(error){if(error.name!=='AbortError')analysis.textContent=error.message}
    finally{if(!controller.signal.aborted)analyze.disabled=!mode.value}
  };
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  dialog.querySelector('[data-crd-reload]').onclick = load;
  button.onclick = () => { dialog.showModal(); load(); };
}
