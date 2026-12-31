// docs/78 §6.1 CommandRegistry: one command object is shared by menu, toolbar and keyboard.
export const DEFAULT_COMMAND_BINDINGS=Object.freeze({
  'search.global':'Ctrl+Shift+F',
  'related.next':'F8',
  'related.previous':'Shift+F8',
  'popup.close':'Escape',
  'focus.next':'Tab',
  'focus.previous':'Shift+Tab'
})
export const PERSONAL_BINDINGS_KEY='ael.commandBindings'

const FIELDS=['id','label','scope','ariaLabel']
const MODIFIER_KEYS=new Set(['Control','Shift','Alt','Meta'])
const NATIVE_FOCUS=new Set(['Tab','Shift+Tab'])
const BROWSER_KEYS=new Set(['Ctrl+L','Ctrl+T','Ctrl+W','Ctrl+R','Alt+F4'])

export function bindingOf(event){
  if(!event||typeof event.key!=='string'||MODIFIER_KEYS.has(event.key))return null
  // Alt+Ctrl digit keys can produce layout-dependent characters.
  const digit=event.ctrlKey&&event.altKey&&!event.metaKey&&!event.shiftKey&&
    /^Digit([1-4])$/.exec(event.code||'')?.[1]
  if(digit)return 'Ctrl+Alt+'+digit
  const key=event.key.length===1?event.key.toUpperCase():event.key
  return [event.ctrlKey||event.metaKey?'Ctrl':'',event.altKey?'Alt':'',event.shiftKey?'Shift':'',key].filter(Boolean).join('+')
}

function editable(target){
  if(!target)return false
  if(target.isContentEditable)return true
  const tag=String(target.tagName||'').toUpperCase()
  return tag==='TEXTAREA'||tag==='SELECT'||(tag==='INPUT'&&!['button','checkbox','radio','submit','reset'].includes(String(target.type||'text')))
}

// storage: {getItem,setItem} for personal (non-project) settings.
// reserved: bindings the host marks as unavailable; the spec gives no list, so default is empty.
export function createCommandRegistry({storage=null,reserved=[],onError=()=>{}}={}){
  const commands=new Map(), reservedSet=new Set([...BROWSER_KEYS,...reserved])
  let overrides={}
  try{
    const raw=storage?.getItem(PERSONAL_BINDINGS_KEY)
    const parsed=raw?JSON.parse(raw):{}
    if(parsed&&typeof parsed==='object'&&!Array.isArray(parsed))
      for(const [id,binding] of Object.entries(parsed))if(typeof binding==='string'||binding===null)overrides[id]=binding
  }catch{overrides={}}

  function binding(id){
    const command=commands.get(id)
    if(!command)return undefined
    const fallback=Object.hasOwn(DEFAULT_COMMAND_BINDINGS,id)?DEFAULT_COMMAND_BINDINGS[id]:null
    return Object.hasOwn(overrides,id)?overrides[id]:command.defaultBinding??fallback
  }
  function conflicts(id,candidate){
    const scope=commands.get(id)?.scope
    const overlaps=other=>!(['spec','right'].includes(scope)&&
      ['spec','right'].includes(other)&&scope!==other)
    return [...commands.keys()].filter(other=>other!==id&&binding(other)===candidate&&
      overlaps(commands.get(other).scope))
  }
  function register(command){
    if(!command||typeof command!=='object')throw TypeError('Command must be an object')
    for(const field of FIELDS)if(typeof command[field]!=='string'||!command[field])throw TypeError(`Command.${field} is required`)
    if(typeof command.enabledPredicate!=='function')throw TypeError('Command.enabledPredicate is required')
    if(typeof command.execute!=='function')throw TypeError('Command.execute is required')
    if(command.defaultBinding!==undefined&&typeof command.defaultBinding!=='string')throw TypeError('Command.defaultBinding must be a string')
    if(commands.has(command.id))throw Error(`Duplicate command: ${command.id}`)
    commands.set(command.id,Object.freeze({...command}))
  }
  function availability(id,context){
    const command=commands.get(id)
    if(!command)return 'unknown'
    let enabled
    try{enabled=command.enabledPredicate(context)}catch{return 'unknown'}
    return enabled===true?'enabled':enabled===false?'disabled':'unknown'
  }
  function describe(id,context={}){
    const command=commands.get(id),status=availability(id,context)
    if(!command)return {id,status,reason:'操作が登録されていません。'}
    let reason=''
    if(status!=='enabled'){
      try{reason=typeof command.disabledReason==='function'?command.disabledReason(context):command.disabledReason||''}catch{}
      if(!reason)reason=status==='unknown'?'操作の利用可否を確認できません。':'現在の作業では実行できません。'
    }
    return {id,label:command.label,scope:command.scope,status,reason,binding:binding(id),
      palette:command.palette===true,target:command.target||null}
  }
  async function execute(id,context){
    try{return {status:'executed',id,result:await commands.get(id).execute(context)}}
    catch(error){
      try{onError({id,error})}catch{}
      return {status:'error',id,error}
    }
  }
  // Menu, toolbar and keyboard share the same availability and execution rules.
  async function run(id,context={}){
    const status=availability(id,context)
    if(status!=='enabled')return {status,id}
    return execute(id,context)
  }
  function lookup(event,context){
    const key=bindingOf(event)
    if(!key||reservedSet.has(key))return null
    const scopes=Array.isArray(context.activeScopes)?new Set(context.activeScopes):null
    const hits=[...commands.keys()].filter(id=>binding(id)===key&&
      (!scopes||scopes.has(commands.get(id).scope)))
    return hits.length===1?hits[0]:hits.length?hits:null
  }
  // Returns {handled,...}; never takes IME composition, reserved keys or plain typing inside inputs.
  async function handleKey(event,context={}){
    if(event.defaultPrevented)return {handled:false,reason:'already-handled'}
    if(event.isComposing||event.keyCode===229)return {handled:false,reason:'composing'}
    if(event.getModifierState?.('AltGraph'))return {handled:false,reason:'editing'}
    const key=bindingOf(event)
    if(!key)return {handled:false,reason:'no-binding'}
    if(NATIVE_FOCUS.has(key))return {handled:false,reason:'native-focus'}
    if(reservedSet.has(key))return {handled:false,reason:'reserved'}
    const plainEdit=!event.ctrlKey&&!event.metaKey&&!event.altKey&&(event.key.length===1||['Backspace','Delete','Enter','ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))
    const ctrlEdit=(event.ctrlKey||event.metaKey)&&!event.shiftKey&&!event.altKey&&['a','c','v','x','y','z'].includes(event.key.toLowerCase())
    if(editable(event.target)&&(plainEdit||ctrlEdit))return {handled:false,reason:'editing'}
    const hit=lookup(event,context)
    if(!hit)return {handled:false,reason:'no-binding'}
    if(Array.isArray(hit))return {handled:false,reason:'ambiguous',ids:hit}
    const status=availability(hit,context)
    if(status!=='enabled')return {handled:false,reason:status,id:hit}
    // Holding a shortcut must not repeatedly save, toggle or open dialogs.
    // Navigation commands can explicitly opt into key repeat.
    if(event.repeat&&commands.get(hit).repeatable!==true){
      event.preventDefault?.()
      return {handled:true,id:hit,reason:'repeat-suppressed'}
    }
    // Browser default actions run before an asynchronous command settles.
    event.preventDefault?.()
    const result=await execute(hit,context)
    if(result.status==='error')return {handled:true,id:hit,reason:'execution-error'}
    return {handled:true,id:hit}
  }
  function setBinding(id,candidate){
    if(!commands.has(id))return {ok:false,reason:'unknown-command'}
    if(candidate!==null&&(typeof candidate!=='string'||!candidate))return {ok:false,reason:'invalid-binding'}
    if(candidate!==null){
      if(reservedSet.has(candidate)||NATIVE_FOCUS.has(candidate))return {ok:false,reason:'reserved'}
      const clash=conflicts(id,candidate)
      if(clash.length)return {ok:false,reason:'conflict',with:clash}
    }
    const next={...overrides,[id]:candidate}
    try{storage?.setItem(PERSONAL_BINDINGS_KEY,JSON.stringify(next))}catch{return {ok:false,reason:'storage'}}
    overrides=next
    return {ok:true}
  }
  function resetBinding(id){
    if(!Object.hasOwn(overrides,id))return {ok:true}
    const {[id]:_,...rest}=overrides
    try{storage?.setItem(PERSONAL_BINDINGS_KEY,JSON.stringify(rest))}catch{return {ok:false,reason:'storage'}}
    overrides=rest
    return {ok:true}
  }
  return {register,run,handleKey,setBinding,resetBinding,binding,describe,
    get:id=>commands.get(id),list:()=>[...commands.values()],
    defaultConflicts:()=>[...commands.keys()].filter(id=>binding(id)&&conflicts(id,binding(id)).length)}
}
