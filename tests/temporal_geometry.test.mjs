import assert from 'node:assert/strict'
import {evaluateTemporalGeometry as evaluate} from '../viewer/features/operation-combination/interaction-preview.mjs'

const point=(edge,operationId,transactionRef='T',domainRef='CLK')=>({edge,operationId,transactionRef,domainRef})
const points={A:point(0,'A'),AE:point(1,'A'),B:point(3,'B'),BE:point(4,'B')}
const relation={kind:'overlap',from:'A',fromEnd:'AE',to:'B',toEnd:'BE',domainRef:'CLK'}
assert.equal(evaluate(relation,points).status,'violated')
assert.equal(evaluate(relation,{...points,B:point(1,'B')}).status,'satisfied')
assert.equal(evaluate({...relation,kind:'during'},{...points,B:point(1,'B')}).status,'satisfied')
assert.equal(evaluate({...relation,kind:'interrupted_by'},{...points,B:point(1,'B')}).status,'satisfied')
assert.equal(evaluate(relation,{...points,BE:point(4,'B','T','OTHER')}).status,'unknown')
assert.equal(evaluate(relation,{...points,AE:point(1,'A','OTHER')}).status,'unknown')
assert.equal(evaluate(relation,{...points,AE:undefined}).status,'unknown')
const before={kind:'before',from:'A',to:'B',domainRef:'CLK',minOffset:1,maxOffset:2}
assert.equal(evaluate(before,points).status,'violated')
assert.equal(evaluate({...before,maxOffset:3},points).status,'satisfied')
assert.equal(evaluate({...before,kind:'same_edge',minOffset:0,maxOffset:0},{...points,B:point(0,'B')}).status,'satisfied')
