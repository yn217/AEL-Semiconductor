// Cross-tab messages contain identifiers and revisions only.
export function reviewNotifications(context,onChange){
  const key='sael.review-change'
  const valid=message=>message&&message.kind==='review-thread'&&
    message.projectId===context.projectId&&message.profileId===context.profileId&&
    typeof message.threadId==='string'&&message.threadId.length<=128&&
    typeof message.snapshotId==='string'&&message.snapshotId.length<=128&&
    Number.isSafeInteger(message.revision)&&message.revision>0
  let channel=null
  try{if(globalThis.BroadcastChannel)channel=new BroadcastChannel(key)}catch{}
  const receive=message=>{if(valid(message))onChange(message)}
  const storage=event=>{
    if(event.key!==key||!event.newValue)return
    try{receive(JSON.parse(event.newValue))}catch{}
  }
  if(channel)channel.onmessage=event=>receive(event.data)
  else globalThis.addEventListener('storage',storage)
  return {
    publish(thread){
      const message={kind:'review-thread',projectId:context.projectId,profileId:context.profileId,
        snapshotId:thread.baseSnapshotId,threadId:thread.id,revision:thread.revision}
      if(!valid(message))return
      if(channel){try{channel.postMessage(message)}catch{}}
      else try{localStorage.setItem(key,JSON.stringify(message));localStorage.removeItem(key)}catch{}
    },
    close(){channel?.close();if(!channel)globalThis.removeEventListener('storage',storage)}
  }
}
