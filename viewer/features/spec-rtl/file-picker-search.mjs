import {yieldToEventLoop} from '../../services/cooperative-yield.mjs'

// Filter large file catalogs without blocking typing. Results are published
// only for the latest query; extensions can reuse a completed subset.
export function createFilePickerSearch(files,{yieldTask=yieldToEventLoop,chunk=2048}={}){
  if(!Number.isSafeInteger(chunk)||chunk<1)throw RangeError('Invalid search chunk')
  const names=files.map(file=>(file.path+' '+file.id).toLocaleLowerCase())
  const positions=new Map(files.map((file,index)=>[file,index]))
  let generation=0,previous='',matches=files
  function cancel(){generation++}
  async function search(value){
    const token=++generation,needle=value.trim().toLocaleLowerCase()
    if(!needle){previous='';matches=files;return files}
    const candidates=needle.startsWith(previous)?matches:files, result=[]
    for(let i=0;i<candidates.length;i++){
      if(i&&i%chunk===0){await yieldTask();if(token!==generation)return null}
      const file=candidates[i]
      if(names[positions.get(file)].includes(needle))result.push(file)
    }
    if(token!==generation)return null
    previous=needle;matches=result
    return result
  }
  return {search,cancel}
}
