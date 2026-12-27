import test from 'node:test'
import assert from 'node:assert/strict'
import {catalogWindow,catalogRowDestination,catalogFocusTarget,CATALOG_ROW_HEIGHT as H} from '../viewer/services/catalog-window.mjs'

test('window bounds preserve full scroll extent for large catalogs',()=>{
  for(const top of [0,H*49,H*5000,H*9999]){
    const w=catalogWindow(top,600,10000,32)
    assert.equal(w.top+(w.end-w.start)*H+w.bottom,10000*H)
    assert.ok(w.end-w.start<20)
    assert.ok(w.start>=0&&w.end<=10000)
  }
})
test('empty and out of range windows remain bounded',()=>{
  assert.deepEqual(catalogWindow(0,600,0),{start:0,end:0,top:0,bottom:0})
  const w=catalogWindow(1e9,600,12)
  assert.equal(w.start,12);assert.equal(w.end,12)
})

test('keyboard destinations use the entire catalog, including unloaded pages',()=>{
  assert.equal(catalogRowDestination(49,'ArrowDown',1000),50)
  assert.equal(catalogRowDestination(50,'PageUp',1000,6.8),44)
  assert.equal(catalogRowDestination(999,'PageDown',1000,6),999)
  assert.equal(catalogRowDestination(2,'Home',1000),0)
  assert.equal(catalogRowDestination(2,'End',1000),999)
  assert.equal(catalogRowDestination(0,'ArrowUp',0),null)
  assert.equal(catalogRowDestination(0,'Enter',1),null)
})

test('focus follows a stable ID through reordering and never substitutes a different row',()=>{
  const a={id:'A'},b={id:'B'}
  assert.equal(catalogFocusTarget([b,a],'A'),a)
  assert.equal(catalogFocusTarget([b],'A'),null)
  assert.equal(catalogFocusTarget([a],null),null)
})
