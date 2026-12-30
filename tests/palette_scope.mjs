import assert from 'node:assert/strict'
import {createCommandRegistry} from '../viewer/state/command-registry.mjs'
import {PALETTE_SCOPES,paletteRowsInScope,paletteCommands,paletteTarget,samePaletteTarget,createPaletteHistory,paletteResultContext} from '../viewer/state/palette-scope.mjs'

const rows=[{id:'R',category:'requirements'},{id:'P',category:'patterns'},{id:'F',category:'files'}]
assert.deepEqual(paletteRowsInScope(rows,'requirements'),[rows[0]])
assert.deepEqual(paletteRowsInScope(rows,'patterns'),[rows[1]])
assert.deepEqual(paletteRowsInScope(rows,'files'),[rows[2]])
assert.equal(paletteRowsInScope(rows,'all'),rows)
assert.deepEqual(paletteRowsInScope(rows,'commands'),[])
assert.deepEqual(paletteRowsInScope(rows,'invalid'),[])
const component={id:'IP-FIFO',category:'components'}
assert.deepEqual(paletteRowsInScope([...rows,component],'components'),[component])
assert.equal(new Set(PALETTE_SCOPES.map(([id])=>id)).size,PALETTE_SCOPES.length)
const history=createPaletteHistory()
history.save('requirements',{term:'FIFO',offset:100,selected:'R101'})
history.save('files',{term:'rtl',offset:0})
assert.deepEqual(history.read('requirements'),{term:'FIFO',offset:100,selected:'R101',scrollTop:0})
history.read('requirements').term='changed'
assert.equal(history.read('requirements').term,'FIFO')
history.save('invalid',{term:'x'})
assert.equal(history.read('invalid').term,'')
assert.equal(paletteResultContext({revision:'r2',reviewState:'proposed'},{snapshotId:'r1',profileId:'sync'}),'版 r2 · 構成 sync · 状態 proposed')
assert.equal(paletteResultContext({},{}),'')

const registry=createCommandRegistry()
let executions=0
registry.register({id:'related.next',label:'次の関連',scope:'workbench',ariaLabel:'次の関連',palette:true,
  target:'related',defaultBinding:'F8',enabledPredicate:ctx=>ctx.allowed,
  disabledReason:'比較対象を選択してください。',execute:()=>++executions})
registry.register({id:'private',label:'非公開',scope:'workbench',ariaLabel:'非公開',
  enabledPredicate:()=>true,execute:()=>++executions})
const before={allowed:true,relatedTarget:'REQ-1 · rtl'},after={allowed:false,relatedTarget:'REQ-2 · rtl'}
assert.equal(paletteTarget({target:'project'},{projectTarget:'FIFO · rev1'}),'FIFO · rev1')
assert.equal(samePaletteTarget({target:'project'},{projectTarget:'rev1'},{projectTarget:'rev2'}),false)
const [command]=paletteCommands(registry,before,'次の関連')
assert.equal(command.status,'enabled')
assert.equal(command.binding,'F8')
assert.equal(paletteTarget(command,before),'REQ-1 · rtl')
assert.equal(samePaletteTarget(command,before,after),false)
assert.equal(samePaletteTarget(command,before,{...before}),true)
assert.equal(paletteCommands(registry,after)[0].reason,'比較対象を選択してください。')
assert.equal(paletteCommands(registry,before,'非公開').length,0)
assert.equal((await registry.run(command.id,after)).status,'disabled')
assert.equal(executions,0)
assert.equal((await registry.run(command.id,before)).status,'executed')
assert.equal(executions,1)
console.log('palette scope ok')

// Identical labels may refer to different scoped objects.
assert.equal(samePaletteTarget({target:'related'},
  {relatedTarget:'REQ-1 · rtl',projectScopeKey:'P/S/F',relatedScopeKey:'u0'},
  {relatedTarget:'REQ-1 · rtl',projectScopeKey:'P/S/F',relatedScopeKey:'u1'}),false)
assert.equal(samePaletteTarget({target:'project'},
  {projectTarget:'P',projectScopeKey:'P/S/F1'},{projectTarget:'P',projectScopeKey:'P/S/F2'}),false)
