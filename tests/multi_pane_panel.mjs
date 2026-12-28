import assert from 'node:assert/strict'
import {createWorkspace,tabKey} from '../viewer/components/multi-pane.mjs'
import {mountMultiPanePanel,describePanel} from '../viewer/components/multi-pane-panel.mjs'

// Minimal DOM: enough to render the panel and click its buttons.
class El{
  constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.listeners={};this.textContent='';this.disabled=false}
  append(...n){this.children.push(...n)}
  replaceChildren(){this.children=[]}
  setAttribute(k,v){this.attrs[k]=v}
  addEventListener(t,f){this.listeners[t]=f}
  click(){if(!this.disabled)this.listeners.click?.()}
  all(){return this.children.flatMap(c=>[c,...c.all()])}
}
const document={createElement:tag=>new El(tag)}
const t=(id,snap='s1')=>({artifactId:id,viewKind:'source',snapshotId:snap,profileId:'p1'})
const ctx={snapshotId:'s1',profileId:'p1'}
function mount(opts={}){
  const root=new El('div'), opened=[]
  const panel=mountMultiPanePanel({document,root,available:e=>e.snapshotId==='s1',openCurrent:c=>opened.push(c),
    workspace:createWorkspace({context:ctx,ratio:40,panes:[
      {id:'L',tabs:[t('spec')],activeTab:tabKey(t('spec')),viewState:{scrollTop:10}},
      {id:'R',tabs:[t('rtl'),t('tb')],activeTab:tabKey(t('tb')),viewState:{scrollTop:99}}]}),...opts})
  const btn=(action,pane)=>root.all().find(b=>b.dataset.mpAction===action&&(!pane||root.all().find(r=>r.dataset.mpPane===pane)?.all().includes(b)))
  return {root,panel,opened,btn}
}

// pin toggles through the rendered button and the aria state follows
let m=mount()
m.btn('pin','R').click()
assert.deepEqual(m.panel.ws.panes[1].pinned,[tabKey(t('tb'))])
assert.equal(m.btn('pin','R').attrs['aria-pressed'],'true')
assert.match(m.root.all().find(e=>e.dataset.mpPane==='R').children[0].textContent,/固定中/)
m.btn('pin','R').click()
assert.deepEqual(m.panel.ws.panes[1].pinned,[])

// follow off, swap keeps ratio, maximize/restore round trip
m.btn('follow','R').click()
assert.equal(m.panel.ws.panes[1].followMode,'off');assert.equal(m.btn('follow','R').attrs['aria-pressed'],'false')
m.btn('swap').click()
assert.equal(m.panel.ws.ratio,40);assert.equal(m.panel.ws.panes[0].viewState.scrollTop,99)
m.btn('maximize','L').click()
assert.equal(m.panel.ws.layoutMode,'maximized')
assert.equal(m.root.all().find(e=>e.dataset.mpPane==='R').dataset.visible,'false')
assert.equal(m.btn('swap').disabled,true);assert.equal(m.btn('restore').disabled,false)
m.btn('restore').click()
assert.equal(m.panel.ws.layoutMode,'two');assert.equal(m.panel.ws.ratio,40)
assert.equal(m.root.all().find(e=>e.dataset.mpPane==='R').dataset.visible,'true')

// history: explicit records, back/forward buttons gate on index, duplicates collapse
m=mount()
assert.equal(m.btn('back').disabled,true)
m.panel.dispatch('record');m.panel.dispatch('record')
assert.equal(m.panel.ws.history.length,1)
m.btn('swap').click();m.panel.dispatch('record')
assert.equal(m.panel.ws.history.length,2);assert.equal(m.btn('back').disabled,false)
m.btn('back').click()
assert.equal(m.panel.ws.panes[0].viewState.scrollTop,10);assert.equal(m.btn('forward').disabled,false)
m.btn('forward').click()
assert.equal(m.panel.ws.panes[0].viewState.scrollTop,99)

// missing snapshot: reason shown, open-current action offered and works
m=mount()
m.panel.dispatch('context',{snapshotId:'s2',profileId:'p1'})
m.panel.dispatch('record')
m.panel.dispatch('back')
assert.equal(m.panel.missing,null)
m=mount()
m.panel.dispatch('record')
m.panel.dispatch('context',{snapshotId:'s2',profileId:'p1'})
m.panel.dispatch('record')
m.btn('back').click()
assert.equal(m.panel.missing,null,'s1 is readable')
m.btn('forward').click()
assert.equal(m.panel.missing?.reason,'snapshot-missing')
const note=m.root.all().find(e=>e.dataset.mpMissing)
assert.ok(note&&note.textContent.includes('s2'))
m.btn('open-current').click()
assert.equal(m.opened.length,1);assert.equal(m.panel.missing,null)
assert.equal(m.root.all().some(e=>e.dataset.mpMissing),false)

// context change: epoch added, old-version tabs are shown as 旧版, unknown active tab as 未判定
m=mount()
m.panel.dispatch('context',{snapshotId:'s2',profileId:'p1'})
assert.equal(m.panel.ws.contextEpoch,1)
assert.ok(describePanel(m.panel.ws).panes.every(p=>p.version==='旧版'))
const unknown={...m.panel.ws,panes:[{...m.panel.ws.panes[0],activeTab:'nope'}]}
assert.equal(describePanel(unknown).panes[0].version,'未判定')

// error paths: no-op on unknown pane / disabled controls
m=mount()
m.panel.dispatch('pin','X');assert.equal(m.panel.ws.panes.every(p=>p.pinned.length===0),true)
m.panel.dispatch('maximize','X');assert.equal(m.panel.ws.layoutMode,'two')
m.panel.dispatch('back');assert.equal(m.panel.ws.historyIndex,-1)

// Controlled viewer commands do not change a shadow workspace. Only the
// viewer's next state update changes the controls and visible layout.
{
  const root=new El('div'), commands=[]
  const ws=mount().panel.ws
  const panel=mountMultiPanePanel({document,root,workspace:{...ws,layoutAvailable:true,layoutWidth:1920},
    onCommand:(...args)=>commands.push(args)})
  const action=id=>root.all().find(b=>b.dataset.mpAction===id)
  action('three').click()
  assert.deepEqual(commands,[['layout',1920,3]])
  assert.equal(panel.ws.layoutMode,'two')
  panel.update({...ws,layoutMode:'three',layoutAvailable:true,layoutWidth:1920,
    panes:ws.panes.map(p=>({...p,controls:{pin:false,follow:true,maximize:true}}))})
  assert.equal(action('three').attrs['aria-pressed'],'true')
  assert.equal(action('pin').disabled,true)
  action('three').click()
  assert.deepEqual(commands.at(-1),['layout',0,3])
}
console.log('multi-pane panel: ok')
