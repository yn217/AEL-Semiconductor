function canonical(value) {
  function check(v) {
    if(typeof v==="string"){for(let i=0;i<v.length;i++){const n=v.charCodeAt(i);if(n>=0xd800&&n<=0xdbff){const next=v.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))throw Error("unpaired surrogate");}else if(n>=0xdc00&&n<=0xdfff)throw Error("unpaired surrogate");}}
    else if(typeof v==="number"){if(!Number.isSafeInteger(v)||v<0)throw Error("invalid integer");}
    else if(Array.isArray(v))v.forEach(check);
    else if(typeof v!=="boolean"&&v!==null)throw Error("unsupported canonical value");
  }
  check(value);return JSON.stringify(value);
}

function byteCompare(a,b){
  // UTF-8 byte order is Unicode scalar order for valid strings.
  const x=Array.from(a,c=>c.codePointAt(0)),y=Array.from(b,c=>c.codePointAt(0));
  for(let i=0;i<Math.min(x.length,y.length);i++)if(x[i]!==y[i])return x[i]-y[i];
  return x.length-y.length;
}

function sortedSet(items){const m=new Map(items.map(v=>[canonical(v),v]));return [...m.keys()].sort(byteCompare).map(k=>m.get(k));}

function decisionCanonical(tableId,profileId,selections,axisIds){
  if(axisIds.length!==new Set(axisIds).size||Object.keys(selections).length!==axisIds.length||axisIds.some(x=>!Object.hasOwn(selections,x)))throw Error("incomplete axis selection");
  if(![tableId,...axisIds,...Object.values(selections)].every(x=>typeof x==="string"&&/^[A-Z][A-Z0-9_-]*$/.test(x))||!/^[A-Za-z0-9_.-]+$/.test(profileId))throw Error("invalid identifier");
  return canonical([tableId,profileId,[...axisIds].sort().map(x=>[x,selections[x]])]);
}

function interactionCanonical(record, operations, resources){
  // The caller must first complete schema, reference, observable, catalog and approval validation.
  // This reference additionally guards the restricted structural/temporal/resource subset.
  if(record.occurrences.length!==2||record.relations.length!==1)return null;
  const r=record.relations[0],dom=record.domainRef;
  if(!["same_edge","before"].includes(r.kind)||r.domainRef!==dom)return null;
  const byId=(rows,id)=>{const v=rows.filter(x=>x.id===id);return v.length===1?v[0]:null;};
  const from=byId(record.occurrences,r.from),to=byId(record.occurrences,r.to);
  if(!from||!to||from===to)return null;
  const steps=record.steps;
  if(new Set(steps.map(s=>s.edge)).size!==steps.length||new Set(steps.map(s=>s.id)).size!==steps.length||steps.some(s=>s.domainRef!==dom||!Number.isSafeInteger(s.edge)||s.edge<0))return null;
  const step=o=>byId(steps,o.stepRef);
  if(!step(from)||!step(to))return null;
  const delta=step(to).edge-step(from).edge;
  if(r.kind==="same_edge"?(delta!==0||r.minOffset!==0||r.maxOffset!==0):(!(Number.isSafeInteger(r.minOffset)&&Number.isSafeInteger(r.maxOffset)&&r.minOffset>=1&&r.maxOffset>=r.minOffset&&delta>=r.minOffset&&delta<=r.maxOffset)))return null;
  const bindings=new Map();
  for(const b of record.resourceBindings){
    if(bindings.has(b.label))return null;
    const resource=byId(resources,b.resourceRef);
    if(!resource||resource.profileId!==record.profileId||resource.domainRef!==dom)return null;
    const axes=resource.identityAxes;
    if(new Set(axes.map(a=>a.id)).size!==axes.length||Object.keys(b.coordinates).length!==axes.length||axes.some(a=>!Object.hasOwn(b.coordinates,a.id)||!a.values.includes(b.coordinates[a.id])))return null;
    bindings.set(b.label,[b.resourceRef,[...axes].sort((a,b)=>byteCompare(a.id,b.id)).map(a=>[a.id,b.coordinates[a.id]])]);
  }
  for(const rel of record.resourceRelations){
    const a=bindings.get(rel.leftLabel),b=bindings.get(rel.rightLabel);
    if(!a||!b||rel.kind==="unknown"||((canonical(a)===canonical(b))!==(rel.kind==="same")))return null;
  }
  for(const o of [from,to]){
    const op=byId(operations,o.operationId),phase=op&&byId(op.phases,o.phaseId);
    if(!op||op.profileId!==record.profileId||!phase||phase.domainRef!==dom||o.resourceLabels.some(l=>!bindings.has(l)||!op.resourceRefs.includes(bindings.get(l)[0])))return null;
  }
  const loc=v=>[v.componentRef,v.instancePath,v.symbol];
  if(record.initialConditions.some(c=>c.domainRef!==dom||c.phase!=="pre"))return null;
  const conditions=sortedSet(record.initialConditions.map(c=>[loc(c.observable),c.domainRef,c.predicateText]));
  const stepList=[...steps].sort((a,b)=>a.edge-b.edge).map(s=>[s.edge,s.domainRef,sortedSet(s.stimuli.map(t=>[loc(t.observable),t.phase,[t.value.type,t.value.value]]))]);
  if(record.expectations.some(e=>!byId(steps,e.stepRef)))return null;
  const points=sortedSet(record.expectations.map(e=>[byId(steps,e.stepRef).edge,loc(e.observable),e.phase]));
  const candidate=order=>{
    const labels=new Map();
    const os=order.map(o=>{if(!labels.has(o.transactionLabel))labels.set(o.transactionLabel,labels.size);return [o.operationId,o.phaseId,step(o).edge,labels.get(o.transactionLabel),sortedSet(o.resourceLabels.map(l=>bindings.get(l)))];});
    return canonical(["ICKEY-1",record.profileId,record.componentRef,record.instancePath,dom,os,[r.kind,r.minOffset,r.maxOffset],conditions,stepList,points]);
  };
  return r.kind==="before"?candidate([from,to]):[candidate([from,to]),candidate([to,from])].sort(byteCompare)[0];
}

export { decisionCanonical, interactionCanonical };
