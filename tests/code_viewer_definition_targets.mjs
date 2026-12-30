import assert from 'node:assert/strict'
import {definitionTargets} from '../viewer/features/spec-rtl/code-viewer.mjs'

const call=dict=>({startLine:4,startColumn:5,endLine:4,endColumn:11,...dict})
const def={startLine:1,startColumn:9,endLine:1,endColumn:10}

const expanded=definitionTargets({kind:'macro-expanded-source',name:'W',expansionSpan:call(),artifactId:'A',span:def,
  origins:[{artifactId:'A',...def},{artifactId:'H',startLine:2,startColumn:9,endLine:2,endColumn:10}]})
assert.equal(expanded.status,'resolved')
assert.deepEqual(expanded.callSite,call())
assert.deepEqual(expanded.targets.map(t=>[t.artifactId,t.span.startLine,t.label]),
  [['A',1,'マクロ定義 1/2'],['H',2,'マクロ定義 2/2']])
assert.deepEqual(definitionTargets({kind:'macro-expanded-source',name:'W',expansionSpan:call(),
  origins:[{artifactId:'A',...def},{artifactId:'H',...def}]}).targets.map(t=>t.artifactId),['A','H'])

const candidate=definitionTargets({kind:'macro-source-candidate',name:'W',expansionSpan:call(),artifactId:'A',span:def})
assert.equal(candidate.targets[0].label,'マクロ定義候補（展開未評価）')
assert.deepEqual(candidate.callSite,call())

const unresolved=definitionTargets({kind:'macro-unresolved',name:'W',reason:'profile-define',expansionSpan:call()})
assert.equal(unresolved.status,'unresolved')
assert.deepEqual(unresolved.targets,[])
assert.deepEqual(unresolved.callSite,call())

const plain=definitionTargets({name:'top',artifactId:'A',span:def})
assert.deepEqual(plain.targets.map(t=>[t.artifactId,t.label]),[['A','定義']])
assert.equal(plain.callSite,null)

assert.equal(definitionTargets(null).status,'none')
assert.equal(definitionTargets({name:'x'}).status,'none')
console.log('Code Viewer definition targets keep call site and definitions apart: PASS')
