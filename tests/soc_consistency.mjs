import assert from 'node:assert/strict'
import {findingState,navigationPaths,buildDiagnosticTree} from '../viewer/features/contracts/soc-consistency.mjs'

const ctx={snapshot:'S1',profile:'P1'}
const f=(o)=>({id:'F1',ruleId:'R',snapshot:'S1',profile:'P1',classification:'fail',...o})
assert.equal(findingState(f({}),ctx),'fail')
assert.equal(findingState(f({snapshot:'S0'}),ctx),'stale')          // 54-AT-05
assert.equal(findingState(f({profile:'P2'}),ctx),'stale')
assert.equal(findingState(f({classification:'ok?'}),ctx),'unknown') // never invent a verdict
assert.equal(findingState(f({snapshot:undefined}),ctx),'unknown')
assert.equal(findingState(f({classification:'not-applicable'}),ctx),'not-applicable') // 54-AT-03
assert.equal(findingState(f({classification:'unjudged'}),ctx),'unjudged')
assert.equal(findingState(f({classification:'derived'}),ctx),'derived')  // Core classes
assert.equal(findingState(f({classification:'stale'}),ctx),'stale')

const a=(instanceRef,role,anchorId)=>({instanceRef,role,anchorId})
const nav=navigationPaths(f({sourceAnchors:[a('u0','spec','A1'),a('u0','rtl','A2'),a('u1','rtl','A3')]}))
assert.equal(nav.bothSides,true)
assert.equal(nav.paths.length,6)
assert.equal(nav.paths.find(p=>p.side==='u1'&&p.role==='spec').missing,true)
assert.equal(nav.paths.find(p=>p.side==='u1'&&p.role==='rtl').missing,false)
assert.equal(navigationPaths(f({})).bothSides,false)
assert.equal(navigationPaths(f({sourceAnchors:[a('u0','rtl','A')]})).bothSides,false)

const t=buildDiagnosticTree([f({hierarchyPath:['top','u0']}),f({id:'F2'})],ctx)
assert.equal(t.children.get('top').children.get('u0').findings.length,1)
assert.equal(t.children.get('(階層未判定)').findings[0].finding.id,'F2')
console.log('soc_consistency ok')
