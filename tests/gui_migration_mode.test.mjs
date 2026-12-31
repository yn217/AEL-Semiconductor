import assert from 'node:assert/strict'
import {migrationModeKey,readMigrationMode,readMigrationHistory,writeMigrationMode,previewMigrationChange,applyMigrationChange} from '../viewer/state/gui-migration-mode.mjs'

const values=new Map()
const storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)}
assert.equal(readMigrationMode(storage,'P','A'),'guided')
assert.equal(writeMigrationMode(storage,'P','A','standard'),true)
assert.equal(readMigrationMode(storage,'P','A'),'standard')
assert.equal(readMigrationMode(storage,'P','B'),'guided')
assert.equal(readMigrationMode(storage,'Q','A'),'guided')
assert.equal(writeMigrationMode(storage,'P','A','guided'),true)
assert.equal(readMigrationMode(storage,'P','A'),'guided')
assert.equal(writeMigrationMode(storage,'P','A','unknown'),false)
assert.equal(writeMigrationMode(storage,'','A','standard'),false)
values.set(migrationModeKey('P','A'),'corrupt')
assert.equal(readMigrationMode(storage,'P','A'),'guided')
const unavailable={getItem(){throw Error('unavailable')},setItem(){throw Error('unavailable')}}
assert.equal(readMigrationMode(unavailable,'P','A'),'guided')
assert.equal(writeMigrationMode(unavailable,'P','A','standard'),false)

const plan=previewMigrationChange(storage,'P','A','standard')
assert.equal(applyMigrationChange(storage,'P','A',plan),true)
const undo=previewMigrationChange(storage,'P','A',null,true)
assert.equal(undo.to,'guided')
assert.equal(applyMigrationChange(storage,'P','B',undo),false)
assert.equal(applyMigrationChange(storage,'P','A',undo),true)
assert.equal(readMigrationMode(storage,'P','A'),'guided')
assert.equal(applyMigrationChange(storage,'P','A',plan),false)

assert.deepEqual(readMigrationHistory(storage,'P','A').map(item=>item.action),['change','rollback'])
assert.deepEqual(readMigrationHistory(storage,'P','B'),[])
assert.equal(readMigrationHistory(unavailable,'P','A').length,0)

values.set(migrationModeKey('legacy','A'),JSON.stringify({mode:'standard'}))
assert.equal(readMigrationMode(storage,'legacy','A'),'standard')
assert.equal(previewMigrationChange(storage,'legacy','A',null,true),null)
assert.equal(writeMigrationMode(storage,'legacy','A','guided'),true)
