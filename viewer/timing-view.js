import {parseTimingChart,timingWindow} from './timing-chart.mjs'

export function setupTimingChart({searchRtl}){
  const button=document.createElement('button')
  button.textContent='Timing Chart'
  document.getElementById('evidence-commands').append(button)
  const panel=document.createElement('dialog')
  panel.className='wave-panel'
  panel.setAttribute('aria-label','Timing Chart 読み取り')
  panel.innerHTML='<header><strong>Timing Chart · 仕様図</strong><button data-close>閉じる</button></header>'+
    '<p>ローカルの tcd v2 を読み取り専用で表示します。時刻はチャートの source-time です。実測証跡ではありません。</p>'+
    '<label>チャート <input data-file type="file" accept=".tcd,application/json"></label>'+
    '<p data-status role="status"></p><div class="wave-layout"><aside>'+
    '<label>信号検索 <input data-search type="search"></label><div data-list></div>'+
    '<button data-more hidden>次の信号</button><div data-chosen></div></aside>'+
    '<main><form data-window><label>開始 source-time <input data-start value="0" inputmode="numeric"></label>'+
    '<label>終了 source-time <input data-end value="1" inputmode="numeric"></label><button>表示</button></form>'+
    '<div class="wave-canvas"><canvas></canvas></div></main></div>'
  document.body.append(panel)
  const $=name=>panel.querySelector('[data-'+name+']')
  const canvas=panel.querySelector('canvas'),ctx=canvas.getContext('2d')
  const chosen=new Map()
  let chart=null,offset=0,ticket=0
  function element(tag,text){const e=document.createElement(tag);e.textContent=text;return e}
  function list(){
    const box=$('list'), query=$('search').value.toLowerCase()
    box.replaceChildren()
    const matches=(chart?.signals||[]).filter(s=>(s.name+' '+s.id).toLowerCase().includes(query))
    for(const s of matches.slice(offset,offset+100)){
      const add=element('button',s.name+' · '+s.type)
      add.onclick=()=>{if(chosen.size<32){chosen.set(s.id,s);render()}}
      box.append(add)
    }
    $('more').hidden=offset+100>=matches.length
  }
  function render(){
    const selection=$('chosen');selection.replaceChildren()
    for(const s of chosen.values()){
      const remove=element('button',s.name+' ×')
      remove.onclick=()=>{chosen.delete(s.id);render()}
      selection.append(remove)
      if(/^[A-Za-z_][A-Za-z0-9_$]*$/.test(s.name)){
        const jump=element('button','RTL 名を検索 · '+s.name)
        jump.onclick=()=>{panel.close();searchRtl(s.name)}
        selection.append(jump)
      }
    }
    const a=$('start').value,b=$('end').value,start=Number(a),end=Number(b)
    if(!/^\d+$/.test(a)||!/^\d+$/.test(b)||!Number.isSafeInteger(start)||
        !Number.isSafeInteger(end)||end<=start||(chart&&end>chart.end)){
      $('status').textContent='有効な source-time 区間を指定してください。';return
    }
    const width=Math.max(480,canvas.parentElement.clientWidth),height=Math.max(70,32+chosen.size*42)
    const dpr=window.devicePixelRatio||1
    canvas.style.width=width+'px';canvas.style.height=height+'px'
    canvas.width=width*dpr;canvas.height=height*dpr;ctx.scale(dpr,dpr)
    ctx.fillStyle='#111b25';ctx.fillRect(0,0,width,height);ctx.font='12px monospace'
    const label=180,px=t=>label+(Number(t)-start)/(end-start)*(width-label-12)
    ctx.fillStyle='#b6c8d4'
    for(let i=0;i<=5;i++){
      const t=start+(end-start)*i/5
      ctx.fillText(String(Math.round(t)),Math.min(px(t),width-60),15)
    }
    let row=0,budget=5000,limited=false
    for(const s of chosen.values()){
      const y=26+row++*42
      ctx.fillStyle='#dceaf2';ctx.fillText(s.name.slice(-24),5,y+20)
      if(!budget){limited=true;continue}
      const window=timingWindow(s,start,end,budget)
      budget-=window.changes.length
      if(window.validBefore!==null)limited=true
      const points=[[start,window.initial],...window.changes.map(([t,v])=>[Number(t),v])]
      const stop=window.validBefore===null?end:Number(window.validBefore)
      for(let i=0;i<points.length;i++){
        const [t,v]=points[i],right=i+1<points.length?points[i+1][0]:stop
        if(right<=t)continue
        ctx.strokeStyle=v===null?'#83929c':'#58d9aa';ctx.beginPath()
        if((s.type==='binary'||s.type==='clock')&&(v==='0'||v==='1')){
          const level=y+(v==='1'?5:29)
          ctx.moveTo(px(t),y+5);ctx.lineTo(px(t),y+29);ctx.moveTo(px(t),level);ctx.lineTo(px(right),level)
        }else{
          ctx.rect(px(t),y+7,px(right)-px(t),21)
          if(px(right)-px(t)>25){ctx.fillStyle='#dceaf2';ctx.fillText(v??'未定',px(t)+3,y+22,Math.max(1,px(right)-px(t)-6))}
        }
        ctx.stroke()
      }
    }
    $('status').textContent=(chart?chart.signals.length+' 信号 · 未対応 '+chart.unsupported.length+' 件':'')+
      (limited?' · 表示上限。区間を狭めてください。':'')
  }
  $('file').onchange=async()=>{
    const current=++ticket,file=$('file').files[0]
    chart=null;chosen.clear();offset=0;list();render()
    if(!file)return
    try{
      if(file.size>4*1024*1024)throw Error('4 MiB 以下のファイルを選択してください。')
      const parsed=parseTimingChart(await file.text())
      if(current!==ticket)return
      chart=parsed;$('start').value='0';$('end').value=String(chart.end)
      list();render()
    }catch(error){if(current===ticket)$('status').textContent=error.message}
  }
  $('search').oninput=()=>{offset=0;list()}
  $('more').onclick=()=>{offset+=100;list()}
  $('window').onsubmit=e=>{e.preventDefault();render()}
  $('close').onclick=()=>panel.close()
  button.onclick=()=>{panel.show();render()}
}
