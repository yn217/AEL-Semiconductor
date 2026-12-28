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
  const scroll=document.createElement('div'), image=document.createElement('img'), status=document.createElement('p')
  scroll.style.cssText='overflow:auto;height:calc(100% - 42px);background:#ddd'
  image.style.cssText='display:block;max-width:100%;height:auto;margin:auto'
  image.alt='登録済み原PDFのページ'
  let current=page
  const show=n=>{
    current=n;caption.textContent=label+' · p.'+n+' / '+total+' '
    prev.disabled=n<=1;next.disabled=n>=total
    status.textContent='原PDFを描画中…';status.hidden=false;image.style.display='none'
    image.src='/api/document-page/'+snapshot+'/'+artifact+'/'+n
  }
  image.onload=()=>{image.style.display='block';status.hidden=true}
  image.onerror=()=>{image.style.display='none';status.hidden=false;status.textContent='原PDFを描画できません。原PDFを開いて確認してください。'}
  prev.onclick=()=>show(current-1);next.onclick=()=>show(current+1);close.onclick=()=>owner.close()
  header.append(caption,prev,next,close);scroll.append(status,image);owner.append(header,scroll)
  owner.addEventListener('close',()=>{owner.remove();if(panel===owner)panel=null},{once:true})
  document.body.append(owner);owner.show();show(page)
}
