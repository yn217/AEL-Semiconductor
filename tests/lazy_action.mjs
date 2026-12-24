import assert from 'node:assert/strict'
import {bindLazyButton} from '../viewer/services/lazy-action.mjs'

class Button extends EventTarget {
  attributes=new Map()
  setAttribute(k,v){this.attributes.set(k,v)}
  removeAttribute(k){this.attributes.delete(k)}
  click(){this.dispatchEvent(new Event('click',{cancelable:true}))}
}
const tick=()=>new Promise(resolve=>setTimeout(resolve,0))
const button=new Button()
let attempts=0, clicks=0, errors=0, release
bindLazyButton(button,async()=>{
  attempts++
  if(attempts===1)throw Error('load failed')
  await new Promise(resolve=>{release=resolve})
  button.addEventListener('click',()=>clicks++)
},()=>errors++)
button.click();await tick()
assert.equal(errors,1)
assert.equal(button.attributes.has('aria-busy'),false)
button.click();button.click();await tick()
assert.equal(attempts,2)
assert.equal(button.attributes.get('aria-busy'),'true')
release();await tick()
assert.equal(clicks,1)
button.click()
assert.equal(clicks,2)
assert.equal(button.attributes.has('aria-busy'),false)
console.log('Lazy actions: PASS')
