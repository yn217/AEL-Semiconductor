// Share identical pin requests across panes and bound concurrent disk copies.
export function createSourcePinQueue(limit=2,maxQueued=128){
  if(!Number.isSafeInteger(limit)||limit<1||!Number.isSafeInteger(maxQueued)||maxQueued<0)
    throw RangeError('Invalid pin queue limits')
  const pending=new Map(), queue=[]
  let active=0, head=0
  function pump(){
    while(active<limit&&head<queue.length){
      const {key,send,resolve,reject}=queue[head++]
      active++
      const finish=()=>{pending.delete(key);active--;pump()}
      Promise.resolve().then(send).then(value=>{finish();resolve(value)},error=>{finish();reject(error)})
    }
    if(head===queue.length){queue.length=0;head=0}
    else if(head>64&&head*2>queue.length){queue.splice(0,head);head=0}
  }
  return {run(key,send){
    if(pending.has(key))return pending.get(key)
    if(active>=limit&&pending.size-active>=maxQueued){
      const error=Error('旧版保存の待機件数が上限に達しました。')
      error.code='PIN_QUEUE_FULL'
      return Promise.reject(error)
    }
    let resolve,reject
    const result=new Promise((a,b)=>{resolve=a;reject=b})
    pending.set(key,result);queue.push({key,send,resolve,reject});pump()
    return result
  }}
}
