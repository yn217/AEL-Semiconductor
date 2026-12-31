import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {tabKeyTarget, applyTablist, captureKeyedFocus, focusIfIdle, restoreDecisionFocus, returnFocus, setStatus, contrastRatio, measureTokens, stateMarker, rangeMarker, findForbiddenDecoration, TOKENS} from '../viewer/components/accessibility.mjs'

test('repaint restores the same keyed control without stealing focus',()=>{
  const body={}, doc={body,documentElement:{},activeElement:null}
  const original={dataset:{focusKey:'fold:12'}}
  const replacement={dataset:{focusKey:'fold:12'},closest:()=>null,focus(){doc.activeElement=this}}
  const container={ownerDocument:doc,contains:node=>node===original,querySelectorAll:()=>[replacement]}
  doc.activeElement=original
  const restore=captureKeyedFocus(container)
  doc.activeElement=body
  assert.equal(restore(),true);assert.equal(doc.activeElement,replacement)
  doc.activeElement={}
  assert.equal(restore(),false)
  doc.activeElement=original
  const restoreMissing=captureKeyedFocus({...container,querySelectorAll:()=>[]})
  doc.activeElement=body
  assert.equal(restoreMissing(),false)
})

test('tab focus roves after pointer focus and skips newly disabled tabs',()=>{
  const doc={activeElement:null}
  const element=()=>({id:'',attrs:{},setAttribute(k,v){this.attrs[k]=v},getAttribute(k){return this.attrs[k]},
    focus(){doc.activeElement=this},click(){this.clicked=true}})
  const tabs=[element(),element(),element()],panel=element()
  const bar=Object.assign(element(),{ownerDocument:doc,querySelectorAll:()=>tabs})
  tabs[0].setAttribute('aria-selected','true')
  applyTablist(bar,'tabs',panel)
  assert.ok(panel.id)
  tabs[1].focus();bar.onfocusin({target:tabs[1]})
  assert.deepEqual(tabs.map(t=>t.tabIndex),[-1,0,-1])
  tabs[2].disabled=true
  bar.onkeydown({key:'ArrowRight',preventDefault(){}})
  assert.equal(doc.activeElement,tabs[0]);assert.ok(tabs[0].clicked)
  assert.deepEqual(tabs.map(t=>t.tabIndex),[0,-1,-1])
})

assert.equal(tabKeyTarget('ArrowRight', 2, 3), 0)
assert.equal(tabKeyTarget('ArrowLeft', 0, 3), 2)
assert.equal(tabKeyTarget('Home', 2, 3), 0)
assert.equal(tabKeyTarget('End', 0, 3), 2)
assert.equal(tabKeyTarget('Enter', 0, 3), null)
assert.equal(tabKeyTarget('ArrowRight', -1, 3), null)
assert.equal(tabKeyTarget('ArrowRight', 0, 0), null)
assert.equal(tabKeyTarget('ArrowRight', 3, 3), null)

const body = {}
const element = () => ({focused: 0, isConnected: true, closest: () => null, focus() { this.focused++ }})
{
  const origin=element(), status=element(), other=element(), body={}
  const doc={activeElement:body,body,documentElement:{}}
  assert.equal(restoreDecisionFocus(origin,status,doc),true)
  assert.equal(origin.focused,1)
  origin.disabled=true
  assert.equal(restoreDecisionFocus(origin,status,doc),true)
  assert.equal(status.focused,1);assert.equal(status.tabIndex,-1)
  doc.activeElement=other
  assert.equal(restoreDecisionFocus(origin,status,doc),false)
  assert.equal(status.focused,1)
}
{
  const other = element(), target = element()
  assert.equal(focusIfIdle(target, {activeElement: other, body, documentElement: {}}), false)
  assert.equal(target.focused, 0)
  assert.equal(focusIfIdle(target, {activeElement: body, body, documentElement: {}}), true)
  assert.equal(target.focused, 1)
}
{
  const opener = element(), inside = element(), elsewhere = element()
  const popup = {contains: e => e === inside}
  assert.equal(returnFocus(opener, popup, {activeElement: inside, body}), true)
  assert.equal(returnFocus(opener, popup, {activeElement: body, body}), true)
  assert.equal(returnFocus(opener, popup, {activeElement: elsewhere, body}), false)
  assert.equal(opener.focused, 2)
  opener.isConnected = false
  assert.equal(returnFocus(opener, popup, {activeElement: body, body}), false)
  assert.equal(returnFocus(null, popup, {activeElement: body, body}), false)
}
{
  const attrs = {}, region = {textContent: '', setAttribute: (k, v) => { attrs[k] = v }}
  assert.equal(setStatus(region, '', {loading: true}), false)
  assert.equal(attrs['aria-busy'], 'true')
  assert.equal(setStatus(region, '3 件'), true)
  assert.equal(attrs['aria-busy'], 'false')
  assert.equal(setStatus(region, '3 件'), false)
  assert.equal(setStatus(region, '4 件'), true)
  assert.equal(region.textContent, '4 件')
}
console.log('accessibility helpers ok')

test('contrast math matches known values',()=>{
  assert.ok(Math.abs(contrastRatio('#000000','#FFFFFF')-21)<1e-9)
  assert.equal(contrastRatio('#FFFFFF','#FFFFFF'),1)
  assert.equal(contrastRatio('red','#FFFFFF'),null)
})

function actualThemeTokens(){
  const css=readFileSync(new URL('../viewer/styles/style.css',import.meta.url),'utf8')
  const root=css.match(/^:root\{[^}]+\}/m)?.[0]
  const light=[...css.matchAll(/^\.light\{[^}]+\}/gm)].map(m=>m[0])
    .find(rule=>rule.includes('--surface-canvas:'))
  assert.ok(root&&light)
  const declarations=rule=>Object.fromEntries([...rule.matchAll(/--([\w-]+):\s*([^;}]+)/g)]
    .map(([,name,value])=>[name,value.trim()]))
  return [['dark',{}],['light',declarations(light)]].map(([theme,overrides])=>{
    const tokens={...declarations(root),...overrides}
    const resolve=(name,seen=new Set())=>{
      assert.ok(!seen.has(name),`cyclic token ${name}`);seen.add(name)
      const value=tokens[name],alias=/^var\(--([\w-]+)\)$/.exec(value||'')
      return alias?resolve(alias[1],seen):value
    }
    return [theme,resolve]
  })
}

test('actual workspace divider boundaries contrast with both themes',()=>{
  for(const [theme,token] of actualThemeTokens())
    for(const bg of ['surface-canvas','surface-panel','surface-subtle'])
      assert.ok(contrastRatio(token('border-strong'),token(bg))>=3,theme+' '+bg)
})

test('actual theme semantic text tokens meet contrast on workspace surfaces',()=>{
  for(const [theme,resolve] of actualThemeTokens()){
    for(const fg of ['text-primary','text-secondary','selection-fg','status-pass','status-warning',
      'status-fail','status-unknown','status-ai'])
      for(const bg of ['surface-canvas','surface-panel','surface-subtle']){
        const ratio=contrastRatio(resolve(fg),resolve(bg))
        assert.ok(ratio!==null&&ratio>=4.5,`${theme} ${fg} on ${bg}: ${ratio}`)
      }
  }
})
test('text tokens meet 4.5:1 on all surfaces (measured)',()=>{
  const bad=measureTokens().filter(r=>r.kind==='text'&&!r.pass)
  assert.deepEqual(bad.map(r=>[r.theme,r.fg,r.bg,r.ratio.toFixed(2)]),[])
})
test('accent.trace meets 3:1 non-text on canvas; line.border is reported as measured',()=>{
  const rows=measureTokens().filter(r=>r.kind==='non-text')
  for(const r of rows.filter(r=>r.fg==='accent.trace'))assert.ok(r.pass,`${r.theme} ${r.ratio}`)
  const border=rows.filter(r=>r.fg==='line.border')
  assert.equal(border.length,2)
  console.log('line.border non-text ratios',border.map(r=>r.theme+':'+r.ratio.toFixed(2)+(r.pass?'':'(below 3:1)')).join(' '))
})
test('state markers carry symbol and label; unknown is the fallback',()=>{
  for(const s of ['trace','review','fail','pass']){
    const m=stateMarker(s);assert.ok(m.symbol&&m.label)
    assert.ok(m.token in TOKENS.light)
  }
  assert.equal(stateMarker('fail').label,'FAIL')
  assert.equal(stateMarker('bogus').label,'未判定')
  assert.equal(stateMarker('toString').label,'未判定')
  assert.equal(stateMarker(undefined).token,'status.unknown')
})
test('primary/secondary/search are distinguishable without color',()=>{
  const p=rangeMarker('primary',1),s=rangeMarker('secondary',2),q=rangeMarker('search')
  const sig=m=>JSON.stringify([m.emphasis,m.underline,m.border,m.number!==null])
  assert.equal(new Set([sig(p),sig(s),sig(q)]).size,3)
  assert.equal(p.number,1);assert.equal(s.number,2);assert.equal(q.number,null)
  assert.equal(rangeMarker('primary',0).number,null)
  assert.equal(rangeMarker('other',1),null)
})
test('forbidden decoration detector',()=>{
  assert.ok(findForbiddenDecoration('a{animation:spin 1s}'))
  assert.ok(findForbiddenDecoration('a{text-shadow:0 0 4px #fff}'))
  assert.ok(findForbiddenDecoration('a{box-shadow:0 0 12px red}'))
  assert.equal(findForbiddenDecoration('a{color:#000;border:1px solid}'),false)
})
