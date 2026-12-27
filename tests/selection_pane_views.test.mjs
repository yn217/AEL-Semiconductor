import assert from 'node:assert/strict'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'

const context=createSelectionContext({project:'P',profile:'X',revisionId:'S'})
context.select('Requirement','REQ-1')
context.paneView('spec',{scrollTop:120,scrollLeft:20,pinned:true,follow:true})
context.paneView('rtl',{scrollTop:300,follow:true})
assert.equal(context.canReveal('spec',true),false)
assert.equal(context.canReveal('rtl'),true)
const checkpoint=context.checkpoint()
context.paneView('rtl',{scrollTop:0,follow:false})
assert.equal(context.canReveal('rtl'),false)
assert.equal(context.canReveal('rtl',true),true)
assert.equal(context.restore(checkpoint),true)
assert.equal(context.value().paneViews.rtl.scrollTop,300)
assert.equal(context.value().paneViews.spec.pinned,true)
context.context({project:'P',profile:'X',revisionId:'S2'})
assert.equal(context.restore(checkpoint),false)
assert.deepEqual(context.value().paneViews,{})
