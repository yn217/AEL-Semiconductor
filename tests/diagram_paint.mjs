import assert from 'node:assert/strict'
import {createDiagramPaint,revealDiagramBounds} from '../viewer/rendering/diagram-paint.mjs'

const changes=[]
const elements=new Map(Array.from({length:20000},(_,i)=>[String(i),{
  classList:{add:cls=>changes.push(['add',i,cls]),remove:cls=>changes.push(['remove',i,cls])}
}]))
const paint=createDiagramPaint(elements)
paint.highlight(['1','2'])
assert.deepEqual(changes.splice(0),[['add',1,'diagram-match'],['add',2,'diagram-match']])
paint.highlight(['2','3'])
assert.deepEqual(changes.splice(0),[['remove',1,'diagram-match'],['add',3,'diagram-match']])
paint.highlight([])
paint.select('4')
changes.length=0
paint.select('4')
assert.deepEqual(changes,[])
paint.select('5')
assert.deepEqual(changes.splice(0),[['remove',4,'diagram-selected'],['add',5,'diagram-selected']])
paint.highlight(['5'])
assert.deepEqual(changes,[['remove',5,'diagram-selected'],['add',5,'diagram-match']])
assert.deepEqual(revealDiagramBounds([10,20,100,50],[15,25,60,60]),[10,20,100,50])
assert.deepEqual(revealDiagramBounds([10,20,100,50],[-5,65,20,80]),[-5,30,100,50])
assert.deepEqual(revealDiagramBounds([10,20,100,50],[0,0,200,100]),[50,25,100,50])
console.log('Diagram paint: PASS')
