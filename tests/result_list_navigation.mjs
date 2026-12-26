import assert from 'node:assert/strict'
import {resultListDestination as move,bindResultListNavigation} from '../viewer/components/result-list-navigation.mjs'

assert.equal(move(3,-1,'ArrowDown'),0)
assert.equal(move(3,-1,'Home'),null)
assert.equal(move(3,0,'ArrowUp'),-1)
assert.equal(move(3,2,'ArrowDown'),2)
assert.equal(move(30,4,'PageDown',10),14)
assert.equal(move(3,1,'End'),2)
assert.equal(move(0,-1,'ArrowDown'),null)
const handlers={},input={addEventListener:(k,f)=>handlers[k]=f,removeEventListener:()=>{},focus(){this.focused=true}}
const buttons=[0,1].map(n=>({focus(){this.focused=true}}))
const results={querySelectorAll:()=>buttons,addEventListener:(k,f)=>handlers['results:'+k]=f,removeEventListener:()=>{}}
bindResultListNavigation(input,results)
const event={target:input,key:'ArrowDown',preventDefault(){this.prevented=true}}
handlers.keydown(event);assert.equal(buttons[0].focused,true);assert.equal(event.prevented,true)
handlers['results:keydown']({target:buttons[0],key:'ArrowUp',preventDefault(){}})
assert.equal(input.focused,true)
console.log('result list navigation: ok')
