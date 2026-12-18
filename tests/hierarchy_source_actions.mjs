import assert from 'node:assert/strict'
import {sourceActions} from '../viewer/hierarchy.js'

// Plain rows keep the single definition button.
assert.deepEqual(sourceActions({artifactId:'ART-TOP',line:6}),[{label:'定義RTLを開く',target:['ART-TOP',6]}])
// A macro body from an include: the expansion site and the definition open separately.
const body=sourceActions({artifactId:'ART-TOP',line:3,macro:{names:['MK_LEAF'],role:'macroBody',resolution:'resolved',
  expansion:{artifactId:'ART-TOP',line:3},origin:{artifactId:'ART-DEFS',line:3},definition:{artifactId:'ART-DEFS',line:3}}})
assert.deepEqual(body.filter(a=>a.target).map(a=>[a.label,...a.target]),
  [['マクロ展開位置を開く','ART-TOP',3],['マクロ定義元を開く','ART-DEFS',3]])
// A macro argument also opens where the argument was written.
const argument=sourceActions({artifactId:'ART-TOP',line:4,macro:{names:['MK_ARG'],role:'macroArgument',resolution:'resolved',
  expansion:{artifactId:'ART-TOP',line:4},origin:{artifactId:'ART-TOP',line:4},definition:{artifactId:'ART-TOP',line:2}}})
assert.deepEqual(argument.filter(a=>a.target).map(a=>a.target),[['ART-TOP',4],['ART-TOP',2],['ART-TOP',4]])
// A profile define has no file: only the expansion site opens; the rest is an unresolved candidate.
const candidate=sourceActions({artifactId:'ART-TOP',line:5,macro:{names:['MK_EXT'],role:'macroBody',resolution:'candidate',
  expansion:{artifactId:'ART-TOP',line:5},origin:null,definition:null}})
assert.deepEqual(candidate.filter(a=>a.target).map(a=>a.target),[['ART-TOP',5]])
assert.ok(candidate.some(a=>!a.target&&a.label.includes('候補・未解決')))
