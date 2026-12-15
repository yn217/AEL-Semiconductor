import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {decisionCanonical, interactionCanonical} from './reference/combination_identity.mjs';
const cases=JSON.parse(readFileSync(new URL('./combination-identity-vectors.json',import.meta.url),'utf8')).cases;
const base=cases.find(x=>x.id==='VEC-IC-01').expectedCanonical;
for(const c of cases){
  const actual=c.kind==='decision'?decisionCanonical(c.tableId,c.profileId,c.selections,c.axisIds):interactionCanonical(c.record,c.operations,c.resources);
  if(Object.hasOwn(c,'expectedCanonical'))assert.equal(actual,c.expectedCanonical,c.id);
  else {assert.notEqual(actual,null,c.id);assert.notEqual(actual,base,c.id);}
  if(c.expectedKey){
    const h=createHash('sha256').update(actual,'utf8').digest('hex');
    assert.equal(c.kind==='decision'?'DC-'+h.toUpperCase():'ICKEY-1:'+h,c.expectedKey,c.id);
  }
  console.log(c.id,'PASS');
}
console.log(cases.length+'/'+cases.length+' reference vectors passed; not product acceptance');
