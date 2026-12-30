const prefix='sael:verification-drafts:v1:'
export function verificationDraftStatus(count,failed){
  return (count?'未保存の判断 '+count+' 件 · この画面のセッション内に保持しています。':'')+
    (failed?' セッション保存に失敗した下書きがあります。再読み込み前に判断を保存してください。':'')
}
export function clearVerificationDrafts(storage){
  try{
    const keys=[]
    for(let i=0;i<storage.length;i++){
      const key=storage.key(i)
      if(key?.startsWith(prefix))keys.push(key)
    }
    for(const key of keys)storage.removeItem(key)
  }catch{}
}
export function verificationDraftStore(storage,scope){
  const parts=[scope.projectId,scope.snapshotId,scope.profileId]
  if(scope.category)parts.push(scope.category)
  const key=prefix+JSON.stringify(parts)
  function read(){try{return JSON.parse(storage.getItem(key)||'{}')||{}}catch{return {}}}
  function write(all){try{storage.setItem(key,JSON.stringify(all));return true}catch{return false}}
  return {
    read(){return read()},
    put(id,value){
      const all=read()
      if(!Object.hasOwn(all,id)&&Object.keys(all).length>=200)return false
      all[id]=value
      return write(all)
    },
    remove(id){const all=read();delete all[id];return write(all)},
    clear(){try{storage.removeItem(key)}catch{}}
  }
}
