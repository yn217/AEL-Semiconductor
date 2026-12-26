const labels=[['成立条件','condition'],['期待結果','expected'],['観測時点','timing'],
  ['観測信号','observables'],['例外','exceptions']]

export function formatStatement({condition,acceptance}){
  const lines=[]
  if(condition)lines.push('適用条件　'+condition)
  for(const item of acceptance){
    const fields=labels.map(([label,key])=>[label,Array.isArray(item[key])?item[key].join(', '):item[key]])
    lines.push(item.id+'\n'+fields.filter(([,v])=>v).map(([label,v])=>label+'　'+v).join('\n'))
  }
  return lines.join('\n\n')
}

// Accept only the explicit format produced above. Free prose is never inferred.
export function parseStatement(text){
  const blocks=text.trim().split(/\r?\n\s*\r?\n/), result={condition:'',acceptance:[]}
  if(!text.trim())throw Error('本文が空です。')
  if(blocks[0].startsWith('適用条件　')){
    result.condition=blocks.shift().slice('適用条件　'.length)
    if(!result.condition||/[\r\n]/.test(result.condition))throw Error('適用条件の形式を確認してください。')
  }
  const ids=new Set()
  for(const block of blocks){
    const [id,...lines]=block.split(/\r?\n/)
    if(!/^[A-Z][A-Z0-9_-]*$/.test(id)||ids.has(id)||!lines.length)throw Error('条件 ID と項目の形式を確認してください。')
    ids.add(id)
    const item={id,condition:'',expected:'',timing:'',observables:[],exceptions:[]}
    const seen=new Set()
    for(const line of lines){
      const field=labels.find(([label])=>line.startsWith(label+'　'))
      if(!field||seen.has(field[1]))throw Error('変換できない行があります。本文は変更されません。')
      const key=field[1], value=line.slice(field[0].length+1)
      if(!value)throw Error('空の項目を確認してください。')
      item[key]=['observables','exceptions'].includes(key)?value.split(',').map(v=>v.trim()).filter(Boolean):value
      seen.add(key)
    }
    result.acceptance.push(item)
  }
  return result
}
