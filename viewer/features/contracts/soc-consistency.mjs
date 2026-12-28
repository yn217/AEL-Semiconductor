// docs/54 9.4: hierarchical SoC diagnostics with navigation to both IP sources.
// Judgement stays in Core; this module only groups, labels and routes what Core returned.
const KNOWN = new Set(['fail', 'pass', 'partial', 'unknown', 'not-applicable', 'unjudged', 'stale', 'derived'])
const ROLES = ['spec', 'rtl', 'diagram']

export function findingState(finding, context) {
  if (!finding.snapshot || !finding.profile) return 'unknown'
  if (finding.snapshot !== context.snapshot || finding.profile !== context.profile) return 'stale'
  return KNOWN.has(finding.classification) ? finding.classification : 'unknown'
}

export function navigationPaths(finding) {
  const anchors = finding.sourceAnchors || []
  const sides = [...new Set(anchors.map(a => a.instanceRef).filter(Boolean))].sort()
  const paths = []
  for (const side of sides) {
    for (const role of ROLES) {
      const hit = anchors.filter(a => a.instanceRef === side && a.role === role)
      paths.push({side, role, anchorIds: hit.map(a => a.anchorId), missing: hit.length === 0})
    }
  }
  return {paths, bothSides: sides.length >= 2}
}

export function buildDiagnosticTree(findings, context) {
  const root = {name: '', children: new Map(), findings: []}
  for (const finding of findings) {
    const path = Array.isArray(finding.hierarchyPath) && finding.hierarchyPath.length ? finding.hierarchyPath : ['(階層未判定)']
    let node = root
    for (const part of path) {
      if (!node.children.has(part)) node.children.set(part, {name: part, children: new Map(), findings: []})
      node = node.children.get(part)
    }
    node.findings.push({finding, state: findingState(finding, context)})
  }
  return root
}

function el(doc, tag, attrs = {}, text) {
  const node = doc.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  return node
}

export function renderSocConsistency(root, payload, context, onSelect, log = []) {
  const doc = root.ownerDocument
  root.replaceChildren()
  root.dataset.snapshot = context.snapshot
  root.dataset.profile = context.profile
  const walk = (node, host) => {
    for (const child of [...node.children.values()].sort((a, b) => a.name.localeCompare(b.name))) {
      const group = el(doc, 'section', {'data-hierarchy': child.name}, '')
      group.append(el(doc, 'h4', {}, child.name))
      for (const {finding, state} of child.findings) {
        const row = el(doc, 'div', {'data-finding': finding.id, 'data-state': state})
        row.append(el(doc, 'span', {}, `${finding.ruleId || '(rule不明)'}: ${state}`))
        const nav = navigationPaths(finding)
        if (!nav.bothSides) row.append(el(doc, 'span', {'data-missing': 'both-sides'}, '片側IPの根拠なし'))
        for (const p of nav.paths) {
          const b = el(doc, 'button', {type: 'button', 'data-side': p.side, 'data-role': p.role}, `${p.side} ${p.role}`)
          if (p.missing || state === 'stale') { b.disabled = true; b.dataset.missing = '1'; b.title = '根拠欠落または版不一致' }
          else b.onclick = () => {
            const selection = {findingId: finding.id, side: p.side, role: p.role, anchorIds: p.anchorIds,
              snapshot: context.snapshot, profile: context.profile}
            log.push(selection)
            onSelect(selection)
          }
          row.append(b)
        }
        const impact = finding.dependencyRefs
        row.append(el(doc, 'span', {'data-impact': Array.isArray(impact) ? String(impact.length) : 'unknown'},
          Array.isArray(impact) ? `影響範囲 ${impact.length}件` : '影響範囲 未判定'))
        group.append(row)
      }
      walk(child, group)
      host.append(group)
    }
  }
  walk(buildDiagnosticTree(payload.findings || [], context), root)
  if (payload.exploration) {
    const section = el(doc, 'section', {'data-soc-exploration': ''})
    section.append(el(doc, 'h4', {}, 'IP間の組合せ探索'))
    for (const row of payload.exploration.rows) {
      section.append(el(doc, 'p', {'data-soc-candidate': row.candidateId, 'data-state': row.state},
        `${row.category} · ${row.ipRefs.join(', ')} · ${row.state} · ${row.obligationRef || '義務未対応'}`))
    }
    root.append(section)
  }
  return log
}
