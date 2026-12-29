import test from 'node:test'
import assert from 'node:assert/strict'
import {candidateIdentifiers,mountDiagramWaveCandidates} from '../viewer/features/waveform/diagram-wave-candidates.mjs'

test('RTL hints omit comments, strings, literals and keywords, and remain bounded',()=>{
  assert.deepEqual(candidateIdentifiers('assign rd_accept = rd_en && !empty; // bogus\n'+
    'logic [3:0] ptr; /* hidden */ $display("ignored"); 1\'b0'),
    ['rd_accept','rd_en','empty','ptr','$display'].filter(x=>x!=='$display').concat('display'))
  assert.equal(candidateIdentifiers(Array.from({length:50},(_,i)=>'signal_'+i).join(' ')).length,24)
})

test('diagram search only offers matching VCD names and passes the selected real signal ID',async()=>{
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.options=[];this.value=''}
    append(...children){this.children.push(...children)}
    replaceChildren(...children){this.children=children;this.options=children;this.value=children[0]?.value||''}
    add(option){this.options.push(option);if(!this.value)this.value=option.value}
    setAttribute(){}
    remove(){this.removed=true}
  }
  const oldDocument=globalThis.document,oldOption=globalThis.Option
  globalThis.document={createElement:tag=>new Element(tag)}
  globalThis.Option=class {constructor(text,value){this.text=text;this.value=value}}
  try{
    const host=new Element('aside'),calls=[],opened=[],sources=[]
    const request=async path=>{
      calls.push(path)
      if(path.startsWith('/api/range/'))return {ok:true,json:async()=>({text:'assign rd_accept = rd_en;'})}
      return {ok:true,json:async()=>({state:'ready',signals:[
        {id:17,name:'top.fifo.rd_accept',width:1},{id:18,name:'top.other_rd_accept',width:1}],nextAfter:null})}
    }
    const mount=mountDiagramWaveCandidates(host,{request,snapshot:{snapshotId:'snap'},
      files:[{id:'RTL',artifactKind:'rtl',hash:'hash'},{id:'VCD',path:'run.vcd'}],
      anchors:[{artifactId:'RTL',span:{startLine:2,startColumn:1,endLine:2,endColumn:27}}],
      openSignal:signal=>opened.push(signal),openSource:source=>sources.push(source)})
    await new Promise(resolve=>setTimeout(resolve,0))
    const root=host.children[0], search=root.children[4], list=root.children[7]
    assert.equal(search.disabled,false)
    await search.onclick()
    assert.equal(list.children.length,1)
    list.children[0].onclick()
    assert.deepEqual(opened,[{artifactId:'VCD',signalId:17,name:'top.fifo.rd_accept',
      sourceCandidate:{artifact:'RTL',hash:'hash',word:'rd_accept',
        span:{startLine:2,startColumn:8,endLine:2,endColumn:17}}}])
    root.children[9].onclick()
    assert.deepEqual(sources,[{artifact:'RTL',hash:'hash',search:true,
      span:{startLine:2,startColumn:8,endLine:2,endColumn:17}}])
    assert.match(calls[1],/search=rd_accept/)
    mount.dispose()
    assert.equal(root.removed,true)
  }finally{globalThis.document=oldDocument;globalThis.Option=oldOption}
})
