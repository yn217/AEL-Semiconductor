import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
function schedule(w,r,phase,end,stop){let out=[];for(let t=0;t<=end;t++){let s="";if(t%w===0)s+="w";if(t>=phase&&(t-phase)%r===0&&!(stop&&t>=stop[0]&&t<stop[1]))s+="r";if(s)out.push([t,s]);}return out;}
for(const v of JSON.parse(readFileSync(new URL('./async-fifo-clock-vectors.json',import.meta.url),'utf8')).vectors)assert.deepEqual(schedule(...v.args),v.expected);
for(let p=0;p<16;p++){const q=(p+1)%16,d=(p^(p>>1))^(q^(q>>1));assert(d&&!(d&(d-1)));}
