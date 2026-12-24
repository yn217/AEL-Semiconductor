import assert from 'node:assert/strict'
import {ancestors} from '../viewer/components/hierarchy.js'

assert.deepEqual([...ancestors('A',new Map([['A','B'],['B','C'],['C','A']]))],['B','C'])
assert.deepEqual([...ancestors('A',new Map([['A','A']]))],[])
const parents=new Map()
for(let i=0;i<100000;i++)parents.set(String(i),String(i+1))
parents.set('100000','50000')
assert.equal([...ancestors('0',parents)].length,100000)
