import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
function partition(l,u,cs,bs){if(l>u)throw Error("range");const s=new Set([l,u+1n]);for(const [op,c] of cs){if(["lt","ge","eq","ne"].includes(op))s.add(c);if(["le","gt","eq","ne"].includes(op))s.add(c+1n);}for(const b of bs){if(b>=l&&b<=u){s.add(b);s.add(b+1n);}}const a=[...s].filter(x=>x>=l&&x<=u+1n).sort((x,y)=>x<y?-1:x>y?1:0);return a.slice(0,-1).map((x,i)=>[String(x),String(a[i+1]-1n)]);}
function choose(n,k){let v=1n;for(let i=1n;i<=k;i++)v=v*(n-i+1n)/i;return v;}
function rgs(k){let out=[];function walk(a,m){if(a.length===k){out.push(a.join(""));return;}for(let i=0;i<=m+1;i++)walk([...a,i],Math.max(m,i));}if(k>0)walk([0],0);return out;}
const v=JSON.parse(readFileSync(new URL('./partition-exploration-vectors.json',import.meta.url),'utf8'));
for(const t of v.partitions)assert.deepEqual(partition(BigInt(t.l),BigInt(t.u),t.comparisons.map(([o,c])=>[o,BigInt(c)]),t.boundaries.map(BigInt)),t.expected,t.id);
for(const t of v.counts){assert.equal(String(t.n?choose(BigInt(t.n+t.k-1),BigInt(t.k)):0n),t.same);assert.equal(String(BigInt(t.n)**BigInt(t.k)),t.ordered);}
assert.deepEqual(rgs(v.transaction.k),v.transaction.expected);
console.log('10 reference vectors passed');
