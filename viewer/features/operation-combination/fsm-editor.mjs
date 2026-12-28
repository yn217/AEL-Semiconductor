// Pure view-model for the FSM editor draw/interaction contract (docs/73 6.2).
// Semantics and diagnostics come from Core/solver; nothing here infers them.
const KINDS = ['initial-undefined', 'guard-overlap', 'priority-missing', 'transition-gap', 'reachability']
const KIND_STATES = new Set(['ok', 'issue', 'unknown'])

export const DIAGNOSTIC_KINDS = Object.freeze([...KINDS])

export function shortLabel(text, max = 12) {
  const chars = [...String(text ?? '')]
  return chars.length <= max ? chars.join('') : chars.slice(0, max - 1).join('') + '…'
}

export function semanticDigest(fsm) {
  const pick = ({ id, label, encoding, code, initial, terminal, anchors, evidenceRefs }) =>
    ({ id, label, encoding, code, initial, terminal, anchors, evidenceRefs })
  const move = ({ id, from, to, event, guard, priority, action, timing, anchors, evidenceRefs }) =>
    ({ id, from, to, event, guard, priority, action, timing, anchors, evidenceRefs })
  return JSON.stringify({
    id:fsm.id,
    states: (fsm.states || []).map(pick),
    transitions: (fsm.transitions || []).map(move),
  })
}

export function edgeViews(fsm) {
  const transitions = fsm.transitions || []
  const groups = new Map()
  for (const t of transitions) {
    const key = [t.from, t.to].join('\u0000')
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(t)
  }
  const pairCount = key => groups.get(key).length
  return transitions.map(t => {
    const key = [t.from, t.to].join('\u0000')
    const same = groups.get(key)
    const reverse = groups.get([t.to, t.from].join('\u0000'))
    const selfLoop = t.from === t.to
    return {
      id: t.id, from: t.from, to: t.to, selfLoop,
      label: t.id + (t.guard == null || t.guard === '' ? ' [guard未定]' : ' [' + shortLabel(t.guard, 16) + ']'),
      direction: selfLoop ? 'self' : t.from + '→' + t.to,
      hasReverse: !selfLoop && !!reverse,
      ordinal: pairCount(key) > 1 ? same.indexOf(t) + 1 : null,
    }
  })
}

export function stateViews(fsm) {
  return (fsm.states || []).map(s => ({ id: s.id, label: shortLabel(s.label ?? s.id),
    initial:s.initial??null, terminal:s.terminal??null, encoding:s.encoding??s.code??null }))
}

// Positions are display data only. Stable input order keeps an unmodified layout reproducible.
export function graphPositions(fsm, layout = {}) {
  const states = fsm.states || [], columns = Math.max(1, Math.ceil(Math.sqrt(states.length)))
  return Object.fromEntries(states.map((s, i) => {
    const p = layout.nodePositions?.[s.id]
    return [s.id, p && Number.isFinite(p.x) && Number.isFinite(p.y) ? {...p} :
      {x: 110 + (i % columns) * 220, y: 90 + Math.floor(i / columns) * 150}]
  }))
}

export function graphEdges(fsm, positions, layout = {}) {
  const views = edgeViews(fsm)
  return views.flatMap(e => {
    const a = positions[e.from], b = positions[e.to]
    if (!a || !b) return []
    const route=layout.edgeRoutes?.[e.id]
    if(Array.isArray(route)&&route.length){
      const points=route.map(p=>Array.isArray(p)?{x:p[0],y:p[1]}:p)
      if(points.every(p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y))){
        const boundary=(center,toward)=>{
          const dx=toward.x-center.x,dy=toward.y-center.y
          const scale=Math.min(dx?38/Math.abs(dx):Infinity,dy?25/Math.abs(dy):Infinity)
          return Number.isFinite(scale)?{x:center.x+dx*scale,y:center.y+dy*scale}:center
        }
        const start=e.selfLoop?{x:a.x-22,y:a.y-20}:boundary(a,points[0])
        const end=e.selfLoop?{x:a.x+22,y:a.y-20}:boundary(b,points.at(-1))
        const middle=points[Math.floor(points.length/2)]
        return [{...e,path:'M '+[start,...points,end].map(p=>p.x+' '+p.y).join(' L '),
          labelX:middle.x,labelY:middle.y-7}]
      }
    }
    if (e.selfLoop) {
      const rise = 54 + ((e.ordinal || 1) - 1) * 24
      return [{...e, path:`M ${a.x-22} ${a.y-20} C ${a.x-65} ${a.y-rise-30}, ${a.x+65} ${a.y-rise-30}, ${a.x+22} ${a.y-20}`,
        labelX:a.x, labelY:a.y-rise-15}]
    }
    const dx=b.x-a.x, dy=b.y-a.y, len=Math.hypot(dx,dy)||1
    const bend=(e.hasReverse?24:0) + ((e.ordinal||1)-1)*24
    const mx=(a.x+b.x)/2-dy/len*bend, my=(a.y+b.y)/2+dx/len*bend
    const sx=a.x+dx/len*37, sy=a.y+dy/len*25, ex=b.x-dx/len*40, ey=b.y-dy/len*27
    return [{...e,path:`M ${sx} ${sy} Q ${mx} ${my} ${ex} ${ey}`,labelX:mx,labelY:my-7}]
  })
}

export function tableRow(fsm, selection) {
  if (!selection || !['state','edge'].includes(selection.kind)) return null
  if (selection.kind === 'edge') {
    const t = (fsm.transitions || []).find(x => x.id === selection.id)
    if (!t) return null
    return { kind: 'edge', id: t.id, from:t.from, to:t.to, event:t.event??null,
      guard: t.guard ?? null, priority: t.priority ?? null,
      action: t.action ?? null, timing: t.timing ?? null, anchors: [...(t.anchors || [])] }
  }
  const s = (fsm.states || []).find(x => x.id === selection.id)
  if (!s) return null
  const touching = (fsm.transitions || []).filter(t => t.from === s.id || t.to === s.id).map(t => t.id)
  return { kind: 'state', id: s.id, label: s.label ?? s.id, encoding: s.encoding ?? s.code ?? null,
    initial:s.initial??null, terminal:s.terminal??null,
    transitions: touching, anchors: [...(s.anchors || [])] }
}

export function selectionSync(fsm, selection) {
  const row = tableRow(fsm, selection)
  if (!row) return { selection: null, tableRowId: null, anchors: [], event: null }
  return { selection: { kind: row.kind, id: row.id }, tableRowId: row.id, anchors: row.anchors,
    event: { type: 'sael:fsm-select', detail: { kind: row.kind, id: row.id, anchors: row.anchors } } }
}

export function applyLayout(layout, op) {
  const next = { ...layout, nodePositions: { ...(layout.nodePositions || {}) },
    edgeRoutes:structuredClone(layout.edgeRoutes||{}),
    viewport: { ...(layout.viewport || { x: 0, y: 0, zoom: 1 }) } }
  const finite=(...values)=>values.every(Number.isFinite)
  if (op.type === 'move') {
    if(typeof op.id!=='string'||!op.id||!finite(op.x,op.y))throw Error('Invalid node position')
    next.nodePositions[op.id] = { x: op.x, y: op.y }
  } else if (op.type === 'align') {
    if(op.axis!==undefined&&!['x','y'].includes(op.axis))throw Error('Invalid alignment axis')
    const ids = op.ids || []
    const axis = op.axis === 'y' ? 'y' : 'x'
    const present = ids.filter(id => next.nodePositions[id])
    if(op.value!==undefined&&!finite(op.value))throw Error('Invalid alignment')
    if (present.length) {
      const value = op.value ?? next.nodePositions[present[0]][axis]
      for (const id of present) next.nodePositions[id] = { ...next.nodePositions[id], [axis]: value }
    }
  } else if (op.type === 'zoom') {
    if(!finite(op.zoom)||op.zoom<=0)throw Error('Invalid zoom')
    next.viewport.zoom = Math.min(10, Math.max(0.01, op.zoom))
  } else if (op.type === 'pan') {
    if(!finite(op.dx,op.dy))throw Error('Invalid pan')
    next.viewport.x += op.dx
    next.viewport.y += op.dy
  } else if(op.type==='route'){
    if(typeof op.id!=='string'||!op.id||!Array.isArray(op.points)||
      !op.points.every(p=>Array.isArray(p)?p.length===2&&finite(...p):p&&finite(p.x,p.y)))
      throw Error('Invalid edge route')
    next.edgeRoutes[op.id]=structuredClone(op.points)
  } else {
    throw new Error('Unknown layout operation: ' + op.type)
  }
  next.layoutRevision = (layout.layoutRevision || 0) + 1
  return next
}

export function semanticEdit(mode, fsm, edit) {
  if (mode !== 'draft') return { ok: false, reason: 'draftモードでのみ意味編集できます。', fsm }
  const target=(fsm.transitions||[]).find(t=>t.id===edit?.id),patch=edit?.patch
  const fields=new Set(['from','to','event','guard','priority','action','timing'])
  if(!target||!patch||typeof patch!=='object'||Array.isArray(patch)||
    Object.keys(patch).some(k=>!fields.has(k))||
    Object.entries(patch).some(([k,v])=>k==='priority'?(v!==null&&!Number.isSafeInteger(v)):
      k==='from'||k==='to'?!(fsm.states||[]).some(s=>s.id===v):v!==null&&typeof v!=='string'))
    return {ok:false,reason:'遷移または変更フィールドが不正です。',fsm}
  const clean={...patch}
  if(typeof clean.guard==='string'&&!clean.guard.trim())clean.guard=null
  const transitions = (fsm.transitions || []).map(t => t.id === edit.id ? { ...t, ...clean } : t)
  return { ok: true, draft: true, fsm: { ...fsm, transitions } }
}

export function deleteImpact(fsm, target) {
  const transitions = fsm.transitions || []
  if (target.kind === 'edge') {
    return { target, edges: [target.id],
      anchors: [...(transitions.find(t => t.id === target.id)?.anchors || [])] }
  }
  const edges = transitions.filter(t => t.from === target.id || t.to === target.id).map(t => t.id)
  const anchors=new Set((fsm.states||[]).find(s=>s.id===target.id)?.anchors||[])
  for(const t of transitions)if(edges.includes(t.id))for(const a of t.anchors||[])anchors.add(a)
  return { target, edges, anchors:[...anchors] }
}

export function requestDelete(mode, fsm, target) {
  if (mode !== 'draft') return { ok: false, reason: 'draftモードでのみ削除できます。' }
  if(!tableRow(fsm,target))return {ok:false,reason:'削除対象が見つかりません。'}
  return { ok: true, requiresConfirm: true, impact: deleteImpact(fsm, target) }
}

// Core results are shown as given; a missing kind is "unknown", never "ok".
export function diagnosticsView(coreDiagnostics) {
  const kinds=[...KINDS,...['initial-ambiguous','guard-duplicate','guard-unknown','dangling-state'].filter(k=>coreDiagnostics?.[k])]
  return kinds.map(kind => {
    const found = coreDiagnostics?.[kind]
    if (!found || !KIND_STATES.has(found.state)) return { kind, state: 'unknown', refs: [] }
    return { kind, state: found.state, refs: [...(found.refs || [])] }
  })
}
