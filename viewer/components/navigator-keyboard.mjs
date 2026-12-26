export function navigatorKeyAction(key,index,rows,{expanded=false,hasChildren=false,tree=true,pageRows=10,hasPrevious=false,hasNext=false}={}){
  if(index<0||index>=rows.length)return null
  if(key==='ArrowLeft'&&tree&&hasChildren&&expanded)return {action:'toggle'}
  if(key==='ArrowRight'&&tree&&hasChildren&&!expanded)return {action:'toggle'}
  if(key==='ArrowRight'&&tree&&expanded&&rows[index+1]?.depth>rows[index].depth)return {action:'focus',index:index+1}
  if(key==='ArrowLeft'&&tree){
    for(let i=index-1;i>=0;i--)if((rows[i].depth||0)<(rows[index].depth||0))return {action:'focus',index:i}
    return null
  }
  if(key==='Enter'||key===' ')return {action:'open'}
  if(key.toLowerCase()==='b')return {action:'bookmark'}
  const page=Number.isFinite(pageRows)?Math.max(1,Math.floor(pageRows)):1
  const offsets={ArrowUp:-1,ArrowDown:1,PageUp:-page,PageDown:page}
  if(key==='Home'||key==='End')return {action:'focus',index:key==='Home'?0:rows.length-1}
  if((key==='ArrowUp'&&index===0||key==='PageUp'&&index<page)&&hasPrevious)return {action:'page',direction:-1}
  if((key==='ArrowDown'&&index===rows.length-1||key==='PageDown'&&index+page>=rows.length)&&hasNext)return {action:'page',direction:1}
  if(Object.hasOwn(offsets,key))return {action:'focus',index:Math.max(0,Math.min(rows.length-1,index+offsets[key]))}
  return null
}
