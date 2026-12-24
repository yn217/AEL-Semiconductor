import assert from 'node:assert/strict'
import {markdownLine, projectReference, diagramReference} from '../viewer/rendering/markdown-line.js'

const files=[{id:'ART-RTL',path:'rtl/fifo.sv',artifactKind:'rtl'},
  {id:'ART-DIAGRAM',path:'specs/fifo.svg',artifactKind:'diagram'}]
const resolve=target=>projectReference('specs/fifo.md',target,files)?.id
for(const target of ['https://example.invalid/x','javascript:alert(1)','//example.invalid/x',
  '../../secret','C:/secret','..\\rtl\\fifo.sv','../rtl/fifo.sv#x','%2e%2e/secret']){
  assert.equal(resolve(target),undefined,target)
}
for(const payload of ['<script>alert(1)</script>','<img src="https://example.invalid/x" onerror="alert(1)">',
  '![image](https://example.invalid/x)','[link](javascript:alert(1))',
  '![local](fifo.svg)','[x](https://example.invalid/x)']){
  const html=markdownLine(payload,[],false,null,false,resolve).html
  assert.doesNotMatch(html,/<(?:script|img|iframe|a|button)\b/i,payload)
}
assert.equal(diagramReference('specs/fifo.md','https://example.invalid/fifo.svg',files),null)
assert.equal(resolve('../rtl/fifo.sv'),'ART-RTL')
const injected=markdownLine('[x](../rtl/fifo.sv)',[],false,null,false,()=> 'X" onclick="alert(1)').html
assert.doesNotMatch(injected,/<button\b/i)
