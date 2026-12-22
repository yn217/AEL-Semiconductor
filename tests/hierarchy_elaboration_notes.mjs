import assert from 'node:assert/strict'
import {elaborationNotes} from '../viewer/components/hierarchy.js'

// A clean build: nothing extra to show.
let notes=elaborationNotes({status:'elaborated',items:[],unresolved:[],unselected:[],unselectedTotal:0})
assert.equal(notes.partial,false); assert.equal(notes.partialText,'')
assert.deepEqual(notes.unresolved,[]); assert.equal(notes.unselected.total,0); assert.equal(notes.limited,false)

// An unresolved package keeps the rest usable but must say so, with its location.
notes=elaborationNotes({status:'partial',errorCount:2,
  unresolved:[{kind:'package',name:'cfg_pkg',file:'ART-RTL',line:7},{kind:'module',name:null,file:null,line:'x'}]})
assert.equal(notes.partial,true); assert.match(notes.partialText,/部分結果/); assert.match(notes.partialText,/2 件/)
assert.equal(notes.unresolved[0].label,"package 'cfg_pkg' が未解決")
assert.equal(notes.unresolved[0].artifactId,'ART-RTL'); assert.equal(notes.unresolved[0].line,7)
assert.equal(notes.unresolved[1].label,'モジュール (名前不明) が未解決')
assert.equal(notes.unresolved[1].artifactId,null); assert.equal(notes.unresolved[1].line,null)

// Unselected generate branches are listed apart; truncation is reported against the real total.
notes=elaborationNotes({status:'elaborated',unselected:[{path:'top.g_off',name:'g_off',artifactId:'ART-RTL',line:12},
  {path:'top.g_x',name:null,artifactId:null,line:null}],unselectedTotal:150,unselectedTruncated:false})
assert.equal(notes.unselected.total,150); assert.equal(notes.unselected.shown,2); assert.equal(notes.unselected.truncated,true)
assert.deepEqual(notes.unselected.items[0],{label:'top.g_off',artifactId:'ART-RTL',line:12})
assert.equal(notes.unselected.items[1].label,'top.g_x (無名)')

// Limits and malformed payloads never throw and never claim a clean result.
assert.equal(elaborationNotes({status:'limit',truncated:true}).limited,true)
assert.equal(elaborationNotes({status:'elaborated',unresolved:'bad',unselected:null}).unresolved.length,0)
// A raw file name (no registered artifact) must not become an openable artifact id.
notes=elaborationNotes({status:'partial',unresolved:[{kind:'package',name:'p',file:'rtl/top.sv',line:3}],
  unselected:[{path:'t.g',artifactId:'C:/x/top.sv',line:4}],unselectedTotal:1})
assert.equal(notes.unresolved[0].artifactId,null); assert.equal(notes.unselected.items[0].artifactId,null)
// status 'limit' alone (without the truncated flag) is still a limited result.
assert.equal(elaborationNotes({status:'limit'}).limited,true)
assert.equal(elaborationNotes({status:'elaborated'}).limited,false)
// The server cap makes the total a lower bound.
assert.equal(elaborationNotes({unselected:[{path:'a'}],unselectedTotal:1,unselectedTruncated:true}).unselected.capped,true)
assert.equal(elaborationNotes({unselected:[{path:'a'}],unselectedTotal:1}).unselected.capped,false)
console.log('hierarchy elaboration notes ok')
