// Synthetic reference checker only. No product, renderer, or sign-off implementation.
import { readFileSync } from 'node:fs';
import { deepStrictEqual } from 'node:assert/strict';
const { cases } = JSON.parse(readFileSync(new URL('./review-export-vectors.json', import.meta.url),'utf8'));
function project(c) {
  const keys = new Set();
  const result = {valid:true,U:c.rows.length,X:0,A:0,pass:0,fail:0,unknown:0,partial:0,not_reviewed:0,waived:0,stale:0};
  const ordinary = new Set(['pass','fail','unknown','partial','not_reviewed']);
  for (const row of c.rows) {
    if (keys.has(row.key)) return {valid:false,error:'duplicate_obligation_key'};
    keys.add(row.key);
    if (row.freshness === 'stale') result.stale++;
    if (row.applicability === 'excluded' && row.exclusionApproved === true) { result.X++; continue; }
    result.A++;
    let state;
    if ((row.applicability && row.applicability !== 'applicable') ||
        row.referenceValid === false || row.conflict ||
        (row.freshness && row.freshness !== 'current')) state = 'unknown';
    else if (row.waiver === 'valid') state = 'waived';
    else {
      const original = row.status === 'waived' ? row.originalStatus : row.status;
      state = ordinary.has(original) ? original : 'unknown';
    }
    result[state]++;
  }
  result.rate = !c.completeUniverse ? 'unknown' : result.A === 0 ? 'N/A' : {numerator:result.pass,denominator:result.A};
  const count = [...ordinary,'waived'].reduce((n,k)=>n+result[k],0);
  deepStrictEqual(count,result.A);
  deepStrictEqual(result.U-result.X,result.A);
  return result;
}
for (const c of cases) {
  deepStrictEqual(project(c),c.expected,c.id);
  deepStrictEqual(project({...c,rows:[...c.rows].reverse()}),c.expected,c.id+' reversed');
  console.log('PASS synthetic',c.id);
}
console.log(cases.length+' synthetic cases passed (including reversed order); product not tested.');
