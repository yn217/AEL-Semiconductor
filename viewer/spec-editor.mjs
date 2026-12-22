export const STATES=['read_only','editing','dirty','validating','review_ready','submitted','conflict','discarded']
const ALLOWED={
  read_only:['editing'],
  editing:['dirty','discarded'],
  dirty:['dirty','validating','discarded'],
  validating:['review_ready','dirty','conflict'],
  review_ready:['submitted','dirty','conflict','discarded'],
  submitted:['conflict'],
  conflict:['discarded'],
  discarded:[]
}
const KINDS=['replace_span','insert_before','insert_after','delete_span','sidecar_update']

export function createSpecEditor({draftId,artifactId,baseSnapshotId,baseDigest}){
  let state='read_only',revision=0,diagnostics=[],composing=null,saved=null
  let ops=[],redo=[]
  const go=next=>{
    if(!ALLOWED[state].includes(next))throw Error(`遷移不可: ${state}→${next}`)
    state=next
  }
  const overlap=(a,b)=>a.range&&b.range&&a.range.start<b.range.end&&b.range.start<a.range.end
  function push(op){
    if(state!=='editing'&&state!=='dirty'&&state!=='review_ready')throw Error('編集中ではありません: '+state)
    if(!KINDS.includes(op.kind))throw Error('未知のkind: '+op.kind)
    if(op.range&&!(op.range.start<=op.range.end))throw Error('範囲が不正です')
    if(ops.some(o=>overlap(o,op)))throw Error('重複範囲の編集は拒否します')
    ops.push(op);redo=[];revision++
    if(state!=='dirty')go('dirty')
  }
  return {
    get state(){return state},
    get draft(){return {draftId,artifactId,baseSnapshotId,baseDigest,revision,operations:[...ops],diagnostics:[...diagnostics],status:state}},
    startEdit(){go('editing')},
    apply(op){
      if(composing){composing.push(op);return}
      push(op)
    },
    compositionStart(){composing=[]},
    compositionEnd(){
      const group=composing;composing=null
      if(!group?.length)return
      push({...group[group.length-1],id:group[0].id,range:group[0].range,children:group})
    },
    undo(){
      if(composing||!ops.length)return false
      redo.push(ops.pop());revision++;return true
    },
    redo(){
      if(composing||!redo.length)return false
      ops.push(redo.pop());revision++;return true
    },
    save(){saved=JSON.stringify(ops);return {draftId,canonicalChanged:false}},
    get isUnsaved(){return ops.length>0&&JSON.stringify(ops)!==saved},
    close(choice){
      if(!this.isUnsaved)return {closed:true,kept:ops.length}
      if(choice==='save'){this.save();return {closed:true,kept:ops.length}}
      if(choice==='discard'){this.discard();return {closed:true,kept:0}}
      if(choice==='cancel'||choice===undefined)return {closed:false,kept:ops.length}
      throw Error('選択は save/discard/cancel のいずれかです')
    },
    discard(){go('discarded');ops=[];redo=[]},
    async validate(check){
      if(composing)throw Error('IME確定前は検査できません')
      go('validating')
      const r=await check(this.draft)
      if(r.status===409){diagnostics=[];go('conflict');return state}
      diagnostics=r.diagnostics??[]
      go(r.ok&&!diagnostics.length?'review_ready':'dirty')
      return state
    },
    async submit(send){
      if(state!=='review_ready')throw Error('検査済みではありません')
      const r=await send(this.draft)
      if(r.status===409){go('conflict');return state}
      go('submitted');return state
    }
  }
}

export function diffView({oldText,candidate,impact={}}){
  const pick=k=>Array.isArray(impact[k])?impact[k]:'unknown'
  return {oldText,candidate,requirements:pick('requirements'),anchors:pick('anchors'),patterns:pick('patterns')}
}

export function threeWay({base,theirs,mine,baseDigest,currentDigest}){
  if(baseDigest===currentDigest)return {conflict:false}
  return {conflict:true,autoMerge:false,base,theirs,mine}
}
