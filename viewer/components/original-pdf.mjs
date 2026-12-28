// Original page images are rendered on demand from the pinned PDF bytes.
let panel=null

export function showOriginalPdf(snapshot,artifact,page,label,total){
  if(!/^[a-f0-9]{64}$/.test(snapshot)||!/^[A-Z][A-Z0-9_-]*$/.test(artifact)||
    !Number.isSafeInteger(page)||!Number.isSafeInteger(total)||page<1||page>total)throw Error('原PDFの位置が無効です。')
  if(panel)panel.close()
  panel=document.createElement('dialog');const owner=panel
  owner.setAttribute('aria-label','原PDF')
  owner.style.cssText='position:fixed;inset:8vh 1vw auto auto;margin:0;width:47vw;height:82vh;max-width:95vw;max-height:95vh;resize:both;overflow:hidden;padding:10px;z-index:20'
  const header=document.createElement('div'), caption=document.createElement('strong')
  const button=text=>{const b=document.createElement('button');b.type='button';b.textContent=text;return b}
  const prev=button('前へ'),next=button('次へ'),close=button('閉じる')
  const smaller=button('−'),larger=button('+'),rotate=button('回転'),scaleLabel=document.createElement('span')
  smaller.setAttribute('aria-label','縮小');larger.setAttribute('aria-label','拡大')
  const scroll=document.createElement('div'), wrapper=document.createElement('div')
  const image=document.createElement('img'), status=document.createElement('p')
  scroll.style.cssText='overflow:auto;height:calc(100% - 42px);background:#ddd'
  wrapper.style.cssText='position:relative;margin:auto'
  image.style.cssText='display:block;position:absolute;left:0;top:0;max-width:none;transform-origin:0 0'
  image.alt='登録済み原PDFのページ'
  let current=page, zoom=1, rotation=0
  const layout=()=>{
    if(!image.naturalWidth||!image.naturalHeight)return
    const turned=rotation%180!==0, fit=Math.min(1,scroll.clientWidth/(turned?image.naturalHeight:image.naturalWidth))
    const w=image.naturalWidth*fit*zoom,h=image.naturalHeight*fit*zoom
    wrapper.style.width=(turned?h:w)+'px';wrapper.style.height=(turned?w:h)+'px'
    image.style.width=w+'px';image.style.height=h+'px'
    const translate=['','translate('+h+'px,0)','translate('+w+'px,'+h+'px)','translate(0,'+w+'px)'][rotation/90]
    image.style.transform=translate+' rotate('+rotation+'deg)'
    scaleLabel.textContent=Math.round(zoom*100)+'%'
    smaller.disabled=zoom<=1;larger.disabled=zoom>=3
  }
  const resize=new ResizeObserver(layout);resize.observe(scroll)
  const show=n=>{
    current=n;caption.textContent=label+' · p.'+n+' / '+total+' '
    prev.disabled=n<=1;next.disabled=n>=total
    status.textContent='原PDFを描画中…';status.hidden=false;image.style.display='none'
    image.src='/api/document-page/'+snapshot+'/'+artifact+'/'+n
  }
  image.onload=()=>{image.style.display='block';status.hidden=true;layout()}
  image.onerror=()=>{image.style.display='none';status.hidden=false;status.textContent='原PDFを描画できません。原PDFを開いて確認してください。'}
  prev.onclick=()=>show(current-1);next.onclick=()=>show(current+1);close.onclick=()=>owner.close()
  smaller.onclick=()=>{zoom=Math.max(1,zoom-.5);layout()}
  larger.onclick=()=>{zoom=Math.min(3,zoom+.5);layout()}
  rotate.onclick=()=>{rotation=(rotation+90)%360;layout()}
  header.append(caption,prev,next,smaller,scaleLabel,larger,rotate,close)
  wrapper.append(image);scroll.append(status,wrapper);owner.append(header,scroll)
  owner.addEventListener('close',()=>{resize.disconnect();owner.remove();if(panel===owner)panel=null},{once:true})
  document.body.append(owner);owner.show();show(page)
}
