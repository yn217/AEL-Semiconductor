import assert from 'node:assert/strict'
import {createCommandRegistry,DEFAULT_COMMAND_BINDINGS,PERSONAL_BINDINGS_KEY,bindingOf} from '../viewer/state/command-registry.mjs'

const memory=()=>{const m=new Map();return {getItem:k=>m.has(k)?m.get(k):null,setItem:(k,v)=>m.set(k,v),m}}
const calls=[]
function build(opts){
  const registry=createCommandRegistry(opts)
  for(const [id,defaultBinding] of Object.entries(DEFAULT_COMMAND_BINDINGS))
    registry.register({id,label:id,scope:'workbench',ariaLabel:id+' aria',defaultBinding,
      enabledPredicate:ctx=>ctx.disabled!==id,execute:()=>{calls.push(id);return id}})
  return registry
}
const key=(k,o={})=>({key:k,preventDefault(){this.prevented=true},target:{tagName:'DIV'},...o})

{ // Independent source panes may share a key without triggering both commands.
  const r=createCommandRegistry()
  for(const scope of ['spec','right'])r.register({id:scope,label:scope,scope,ariaLabel:scope,
    enabledPredicate:()=>true,execute:()=>scope})
  assert.equal(r.setBinding('spec','Ctrl+Alt+J').ok,true)
  assert.equal(r.setBinding('right','Ctrl+Alt+J').ok,true)
  const event=()=>key('j',{ctrlKey:true,altKey:true})
  assert.equal((await r.handleKey(event(),{activeScopes:['spec']})).id,'spec')
  assert.equal((await r.handleKey(event(),{activeScopes:['right']})).id,'right')
  assert.equal((await r.handleKey(event(),{activeScopes:['workbench']})).handled,false)
  r.register({id:'global',label:'global',scope:'workbench',ariaLabel:'global',
    enabledPredicate:()=>true,execute:()=>true})
  assert.equal(r.setBinding('global','Ctrl+Alt+J').reason,'conflict')
}

{ // Omitted bindings use the documented defaults, while personal unbinding wins.
  const r=createCommandRegistry({storage:memory()})
  for(const id of ['related.next','toString'])r.register({id,label:id,scope:'workbench',ariaLabel:id,
    enabledPredicate:()=>true,execute:()=>id})
  assert.equal(r.binding('related.next'),'F8')
  assert.equal(r.binding('toString'),null)
  assert.equal((await r.handleKey(key('F8'))).id,'related.next')
  assert.equal(r.setBinding('related.next',null).ok,true)
  assert.equal(r.binding('related.next'),null)
  assert.equal(r.resetBinding('related.next').ok,true)
  assert.equal(r.binding('related.next'),'F8')
}

{ // Default prevention must happen during dispatch, before async completion.
  const r=createCommandRegistry()
  let finish, checks=0
  r.register({id:'async',label:'Async',scope:'s',ariaLabel:'Async',defaultBinding:'F3',
    enabledPredicate:()=>{checks++;return true},
    execute:()=>new Promise(resolve=>{finish=resolve})})
  const event=key('F3'), pending=r.handleKey(event)
  assert.equal(event.prevented,true)
  assert.equal(checks,1)
  finish('done')
  assert.deepEqual(await pending,{handled:true,id:'async'})
  r.register({id:'pane',label:'Pane',scope:'s',ariaLabel:'Pane',defaultBinding:'Ctrl+Alt+1',
    enabledPredicate:()=>true,execute:()=>true})
  const digit=key('¡',{ctrlKey:true,altKey:true,code:'Digit1'})
  assert.equal((await r.handleKey(digit)).id,'pane')
  const altGraph=key('¡',{ctrlKey:true,altKey:true,code:'Digit1',getModifierState:()=>true})
  assert.equal((await r.handleKey(altGraph)).reason,'editing')
  assert.ok(!altGraph.prevented)
}

{ // contract shape and validation
  const r=createCommandRegistry()
  assert.throws(()=>r.register({id:'a'}),TypeError)
  const ok={id:'a',label:'A',scope:'s',ariaLabel:'A',enabledPredicate:()=>true,execute:()=>1}
  r.register(ok);assert.throws(()=>r.register(ok),/Duplicate/)
  assert.throws(()=>r.register({...ok,id:'b',ariaLabel:''}),TypeError)
  assert.equal(r.binding('a'),null)
  assert.equal(r.binding('missing'),undefined)
}
{ // menu/toolbar/keyboard share execute; defaults
  const r=build();calls.length=0
  assert.deepEqual(await r.run('search.global'),{status:'executed',id:'search.global',result:'search.global'})
  const e=key('F',{ctrlKey:true,shiftKey:true})
  assert.deepEqual(await r.handleKey(e),{handled:true,id:'search.global'})
  assert.ok(e.prevented)
  assert.equal((await r.handleKey(key('F8',{shiftKey:true}))).id,'related.previous')
  assert.equal((await r.handleKey(key('F8'))).id,'related.next')
  assert.equal((await r.handleKey(key('Escape'))).id,'popup.close')
  const tab=key('Tab',{shiftKey:true})
  assert.equal((await r.handleKey(tab)).reason,'native-focus')
  assert.ok(!tab.prevented)
  assert.deepEqual(calls.slice(0,2),['search.global','search.global'])
  assert.deepEqual(r.defaultConflicts(),[])
}
{ // disabled / unknown / throwing predicate are not executed or treated as enabled
  const r=build();calls.length=0
  assert.equal((await r.run('related.next',{disabled:'related.next'})).status,'disabled')
  const e=key('F8');assert.equal((await r.handleKey(e,{disabled:'related.next'})).reason,'disabled')
  assert.ok(!e.prevented)
  assert.equal((await r.run('nope')).status,'unknown')
  r.register({id:'bad',label:'b',scope:'s',ariaLabel:'b',enabledPredicate:()=>{throw Error('x')},execute:()=>calls.push('bad')})
  assert.equal((await r.run('bad')).status,'unknown')
  assert.equal((await r.run('bad')).id,'bad')
  assert.ok(!calls.includes('bad'))
  r.register({id:'maybe',label:'m',scope:'s',ariaLabel:'m',enabledPredicate:()=>undefined,execute:()=>calls.push('maybe')})
  assert.equal((await r.run('maybe')).status,'unknown')
  assert.ok(!calls.includes('maybe'))
}
{ // IME, reserved, editing are not hijacked
  const r=build({reserved:['Ctrl+Shift+F']});calls.length=0
  assert.equal((await r.handleKey(key('F8',{isComposing:true}))).reason,'composing')
  assert.equal((await r.handleKey(key('Process',{keyCode:229}))).reason,'composing')
  assert.equal((await r.handleKey(key('F8',{keyCode:229}))).reason,'composing')
  assert.equal((await r.handleKey(key('F',{ctrlKey:true,shiftKey:true}))).reason,'reserved')
  assert.equal(r.setBinding('related.next','Ctrl+Shift+F').reason,'reserved')
  const r2=build();r2.setBinding('search.global','F')
  const input={tagName:'INPUT',type:'text'}
  assert.equal((await r2.handleKey(key('f',{target:input}))).reason,'editing')
  assert.equal((await r2.handleKey(key('f',{target:{tagName:'DIV',isContentEditable:true}}))).reason,'editing')
  assert.equal((await r2.handleKey(key('f',{target:{tagName:'DIV'}}))).handled,true)
  assert.equal((await r2.handleKey(key('F8',{target:input}))).handled,true)
  assert.equal((await r2.handleKey(key('c',{ctrlKey:true,target:input}))).reason,'editing')
  assert.equal((await r2.handleKey(key('Control',{ctrlKey:true}))).reason,'no-binding')
  assert.deepEqual(calls,['search.global','related.next'])
}
{ // changeable bindings, conflicts, personal storage only
  const s=memory(),r=build({storage:s})
  assert.deepEqual(r.setBinding('search.global','F8'),{ok:false,reason:'conflict',with:['related.next']})
  assert.equal(r.setBinding('search.global','').reason,'invalid-binding')
  assert.equal(r.setBinding('nope','X').reason,'unknown-command')
  assert.equal(s.m.size,0)
  assert.deepEqual(r.setBinding('related.next','F9'),{ok:true})
  assert.equal(r.binding('related.next'),'F9')
  assert.equal((await r.handleKey(key('F8'))).reason,'no-binding')
  assert.equal((await r.handleKey(key('F9'))).id,'related.next')
  assert.deepEqual(Object.keys(JSON.parse(s.m.get(PERSONAL_BINDINGS_KEY))),['related.next'])
  assert.equal(build({storage:s}).binding('related.next'),'F9')
  r.setBinding('related.next',null);assert.equal(r.binding('related.next'),null)
  r.resetBinding('related.next');assert.equal(r.binding('related.next'),'F8')
  const failing={getItem:()=>null,setItem:()=>{throw Error('quota')}}
  const r3=build({storage:failing});assert.equal(r3.setBinding('related.next','F9').reason,'storage')
  assert.equal(r3.binding('related.next'),'F8')
  for(const raw of ['{bad','[1]','null','{"related.next":5}'])
    assert.equal(build({storage:{getItem:()=>raw,setItem(){}}}).binding('related.next'),'F8')
}
{ // duplicate default bindings are reported, not silently resolved
  const r=createCommandRegistry()
  for(const id of ['x','y'])r.register({id,label:id,scope:'s',ariaLabel:id,defaultBinding:'F2',enabledPredicate:()=>true,execute:()=>id})
  assert.deepEqual(r.defaultConflicts(),['x','y'])
  const e=key('F2');assert.deepEqual(await r.handleKey(e),{handled:false,reason:'ambiguous',ids:['x','y']})
  assert.ok(!e.prevented)
  assert.equal(bindingOf({key:'a',ctrlKey:true}),'Ctrl+A')
}
{ // Native browser and already handled keys must not be intercepted.
  const r=build()
  const e=key('l',{ctrlKey:true})
  assert.equal(r.setBinding('search.global','Ctrl+L').reason,'reserved')
  assert.equal((await r.handleKey(e)).handled,false);assert.ok(!e.prevented)
  const handled=key('F8',{defaultPrevented:true})
  assert.equal((await r.handleKey(handled)).reason,'already-handled')
  assert.equal(r.setBinding('related.next','Tab').reason,'reserved')
}
{ // Rejected commands are reported to the host for both menu and keyboard.
  const errors=[],r=createCommandRegistry({onError:e=>errors.push(e.id)})
  r.register({id:'broken',label:'Broken',scope:'s',ariaLabel:'Broken',defaultBinding:'F4',
    enabledPredicate:()=>true,execute:async()=>{throw Error('unavailable')}})
  assert.equal((await r.run('broken')).status,'error')
  const event=key('F4')
  assert.deepEqual(await r.handleKey(event),{handled:true,id:'broken',reason:'execution-error'})
  assert.ok(event.prevented)
  assert.deepEqual(errors,['broken','broken'])
}
console.log('command registry ok')
{
  const r=createCommandRegistry(),calls=[]
  for(const [id,binding,repeatable] of [['save','F3',false],['next','F4',true]])
    r.register({id,label:id,scope:'s',ariaLabel:id,defaultBinding:binding,repeatable,
      enabledPredicate:()=>true,execute:()=>calls.push(id)})
  await r.handleKey(key('F3'))
  const repeated=key('F3',{repeat:true})
  assert.equal((await r.handleKey(repeated)).reason,'repeat-suppressed')
  assert.ok(repeated.prevented)
  await r.handleKey(key('F4',{repeat:true}))
  assert.deepEqual(calls,['save','next'])
}
