import assert from 'node:assert/strict'
import {comparisonSegments} from '../viewer/components/inspector.mjs'

const contained=comparisonSegments('読出😀', 'REQ: 読出😀 を禁止')
assert.deepEqual(contained.source,[
  {text:'REQ: ',kind:'context'},{text:'読出😀',kind:'equal'},{text:' を禁止',kind:'context'}])
const changed=comparisonSegments('信号😀=0 保持','信号😀=1 保持')
assert.deepEqual(changed.statement,[
  {text:'信号😀=',kind:'equal'},{text:'0',kind:'changed'},{text:' 保持',kind:'equal'}])
assert.equal(changed.source[1].text,'1')
assert.deepEqual(comparisonSegments(' a\n b ','a b').statement,[{text:'a b',kind:'equal'}])
assert.deepEqual(comparisonSegments('','').source,[])
