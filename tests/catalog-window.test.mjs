import test from 'node:test'
import assert from 'node:assert/strict'
import {catalogWindow,CATALOG_ROW_HEIGHT as H} from '../viewer/services/catalog-window.mjs'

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
