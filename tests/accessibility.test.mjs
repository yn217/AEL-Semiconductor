import test from 'node:test'
import assert from 'node:assert/strict'
import {contrastRatio,measureTokens,stateMarker,rangeMarker,findForbiddenDecoration,TOKENS} from '../viewer/accessibility.mjs'

test('contrast math matches known values',()=>{
  assert.ok(Math.abs(contrastRatio('#000000','#FFFFFF')-21)<1e-9)
  assert.equal(contrastRatio('#FFFFFF','#FFFFFF'),1)
  assert.equal(contrastRatio('red','#FFFFFF'),null)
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
