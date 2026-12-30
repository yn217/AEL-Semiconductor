// Local, opt-in measurements. No source text, coordinates or identifiers are
// retained in the exported report.
export function createReviewSessionMeasurement(now=()=>performance.now()){
  let active=false, started=null, ended=null, current=null, lastId=null, samples=[], interrupted=0, focusLoss=0
  let distance=0, point=null, scrolls=new Map(), reversals=0, mismatches=0, revisits=0, visited=new Set()
  function reset(){
    current=null;lastId=null;ended=null;samples=[];interrupted=0;focusLoss=0;distance=0;point=null;scrolls=new Map();reversals=0
    mismatches=0;revisits=0;visited=new Set()
  }
  function report(){
    const sorted=samples.slice().sort((a,b)=>a-b)
    return {active,completed:samples.length,target:100,targetReached:samples.length>=100,
      elapsedMs:started===null?0:Math.max(0,(ended??now())-started),interrupted,focusLoss,pointerDistancePx:distance,
      scrollReversals:reversals,selectionMismatches:mismatches,revisits,decisionMs:{samples:samples.slice(),p50:sorted.length?sorted[Math.ceil(sorted.length*.5)-1]:null,
        p95:sorted.length?sorted[Math.ceil(sorted.length*.95)-1]:null}}
  }
  return {
    start(){reset();started=now();active=true},
    get active(){return active},
    select(id){
      if(!active||lastId===id)return
      if(current)interrupted++
      lastId=id
      if(id){if(visited.has(id))revisits++;if(visited.size<1000)visited.add(id)}
      current=id?{id,start:now()}:null
    },
    complete(id){
      if(!active||samples.length>=1000)return false
      if(current?.id!==id){mismatches++;return false}
      samples.push(Math.max(0,now()-current.start));current=null
      return true
    },
    pointer(x,y){
      if(!active||!Number.isFinite(x)||!Number.isFinite(y))return
      if(point)distance+=Math.hypot(x-point.x,y-point.y)
      point={x,y}
    },
    scroll(pane,top){
      if(!active||!Number.isFinite(top))return
      const last=scrolls.get(pane)
      const direction=last?Math.sign(top-last.top):0
      if(direction&&last?.direction&&direction!==last.direction)reversals++
      scrolls.set(pane,{top,direction:direction||last?.direction||0})
    },
    blur(){if(active){focusLoss++;point=null}},
    stop(){ended=now();active=false;current=null;point=null;scrolls.clear();return report()},
    report
  }
}
