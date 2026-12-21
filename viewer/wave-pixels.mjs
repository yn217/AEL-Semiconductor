// Summarize transitions sharing a screen pixel. Times remain integer ticks.
export function wavePixels(events,start,end,width){
  if(end<=start||width<1)return []
  const pixels=Math.floor(width), span=end-start, buckets=[]
  let previous=events[0]?.[1]??null
  function include(bucket,value){
    if(typeof value!=='string'||!/^[01]+$/.test(value)){bucket.unknown=true;return}
    const number=BigInt('0b'+value)
    if(bucket.min===null||number<bucket.min)bucket.min=number
    if(bucket.max===null||number>bucket.max)bucket.max=number
  }
  for(let i=1;i<events.length-1;i++){
    const [time,value]=events[i], tick=BigInt(time)
    if(tick<start){previous=value;continue}
    if(tick>end)break
    if(value===previous)continue
    const x=Math.min(pixels-1,Number((tick-start)*BigInt(pixels)/span))
    let bucket=buckets[buckets.length-1]
    if(!bucket||bucket.x!==x){
      bucket={x,count:0,first:previous,last:previous,min:null,max:null,unknown:false}
      include(bucket,previous);buckets.push(bucket)
    }
    bucket.count++;include(bucket,value)
    bucket.last=value;previous=value
  }
  return buckets
}
