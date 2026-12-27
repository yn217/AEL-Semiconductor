import assert from 'node:assert/strict'
import {migrationModeKey,readMigrationMode,writeMigrationMode} from '../viewer/state/gui-migration-mode.mjs'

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
