export function verificationDraftStore(storage,scope){
  const key='sael:verification-drafts:v1:'+JSON.stringify([scope.projectId,scope.snapshotId,scope.profileId])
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
