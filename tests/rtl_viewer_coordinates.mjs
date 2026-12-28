import assert from 'node:assert/strict'
import {createSourceMap,resolveSpan,decorateLines,revealLine,revealSpan,utf16Index,utf16Columns,lineSegments} from '../viewer/features/spec-rtl/rtl-viewer.mjs'

const enc=s=>new TextEncoder().encode(s)
const bom=new Uint8Array([0xef,0xbb,0xbf])
const cat=(...a)=>{const o=new Uint8Array(a.reduce((n,x)=>n+x.length,0));let p=0;for(const x of a){o.set(x,p);p+=x.length}return o}

// BOM + CRLF + tab + emoji (4 bytes, 2 UTF-16 units) + CJK (3 bytes)
const text='a\tb😀c\r\nあ=1;\r\nend'
const bytes=cat(bom,enc(text))
const map=createSourceMap(bytes)
assert.equal(map.lineCount,3)
assert.deepEqual(map.positionOfByte(3),{ok:true,line:1,column:1})
// 'a'(3) tab(4) 'b'(5) emoji(6..9) 'c'(10) CR(11) LF(12) あ(13)
assert.deepEqual(map.positionOfByte(4),{ok:true,line:1,column:2})
assert.deepEqual(map.positionOfByte(10),{ok:true,line:1,column:5})
assert.deepEqual(map.positionOfByte(11),{ok:true,line:1,column:6}) // line end
assert.deepEqual(map.positionOfByte(13),{ok:true,line:2,column:1})
assert.deepEqual(map.positionOfByte(16),{ok:true,line:2,column:2})
// UTF-16 conversion: emoji counts 2 units; tab counts 1
assert.equal(map.utf16Column(1,5),6)
assert.equal(map.utf16Column(1,4),4)

// Round trip every valid byte offset
let checked=0
for(let b=0;b<=bytes.length;b++){
  const p=map.positionOfByte(b)
  if(!p.ok)continue
  assert.equal(map.byteOfPosition(p.line,p.column).byte,b);checked++
}
assert.ok(checked>=15)

// Diagnostics, never nearest
for(const [b,code] of [[1,'offset-inside-bom'],[7,'offset-inside-character'],[12,'offset-inside-terminator'],
  [-1,'offset-out-of-range'],[bytes.length+1,'offset-out-of-range'],[1.5,'offset-out-of-range']])
  assert.equal(map.positionOfByte(b).diagnostic?.code,code,String(b))
assert.equal(map.byteOfPosition(1,7).diagnostic.code,'position-out-of-range')
assert.equal(map.byteOfPosition(4,1).diagnostic.code,'position-out-of-range')
assert.equal(map.byteOfPosition(1,0).diagnostic.code,'position-out-of-range')

// Spans: byte form and code point form agree; end exclusive
const a=resolveSpan(map,{startByte:6,endByte:10})
assert.deepEqual([a.startLine,a.startColumn,a.endLine,a.endColumn,a.startUtf16,a.endUtf16],[1,4,1,5,3,5])
const b=resolveSpan(map,{startLine:1,startColumn:4,endLine:1,endColumn:5})
assert.equal(b.startByte,6);assert.equal(b.endByte,10)
assert.equal(resolveSpan(map,{startByte:6,endByte:6}).diagnostic.code,'span-empty-or-reversed')
assert.equal(resolveSpan(map,{startByte:10,endByte:6}).ok,false)
assert.equal(resolveSpan(map,{startByte:7,endByte:10}).ok,false)
assert.equal(resolveSpan(map,null).ok,false)
// multi-line
assert.equal(resolveSpan(map,{startLine:1,startColumn:2,endLine:2,endColumn:3}).ok,true)

// Empty file, no BOM, LF only, invalid UTF-8
assert.equal(createSourceMap(new Uint8Array()).lineCount,1)
const lf=createSourceMap(enc('x\ny\n'))
assert.equal(lf.lineCount,3)
assert.deepEqual(lf.positionOfByte(4),{ok:true,line:3,column:1})
const bad=createSourceMap(new Uint8Array([0x61,0xff,0x0a,0x62]))
assert.equal(bad.positionOfByte(1).diagnostic.code,'invalid-utf8')
assert.equal(bad.positionOfByte(3).ok,true)

// Decorations: layers separate, primary wins, gutter counts overlaps
const d=decorateLines([
  {id:'p',layer:'primary',span:{startLine:2,startColumn:1,endLine:3,endColumn:4}},
  {id:'s',layer:'secondary',span:{startLine:3,startColumn:1,endLine:3,endColumn:2}},
  {id:'f',layer:'search',span:{startLine:3,startColumn:2,endLine:4,endColumn:1}},
  {id:'x',layer:'bogus',span:{startLine:3,startColumn:1,endLine:3,endColumn:2}}],1,10)
assert.equal(d.get(2).gutter,1)
assert.equal(d.get(3).gutter,3)
assert.equal(d.get(3).primary,true)
assert.deepEqual(d.get(3).layers,{primary:['p'],secondary:['s'],search:['f']})
assert.equal(d.has(4),false) // end at column 1 excludes that line
assert.equal(d.has(1),false)

// Reveal: minimal expansion, no move when on screen
const folds=[{start:10,end:30},{start:12,end:20},{start:40,end:50}]
assert.deepEqual(revealLine(folds,15,{first:1,last:60}),{expand:[folds[0],folds[1]],scroll:false})
assert.deepEqual(revealLine(folds,25,{first:1,last:60}),{expand:[folds[0]],scroll:false})
assert.deepEqual(revealLine(folds,5,{first:1,last:60}),{expand:[],scroll:false})
assert.deepEqual(revealLine(folds,5,{first:20,last:60}),{expand:[],scroll:true})
const rv=revealSpan(map,{startByte:7,endByte:10},folds,{first:1,last:2})
assert.deepEqual([rv.ok,rv.expand,rv.scroll,rv.diagnostic.code],[false,[],false,'offset-inside-character'])
assert.equal(revealSpan(map,{startByte:3,endByte:4},[],{first:1,last:2}).scroll,false)

// Code point column -> UTF-16 index on the displayed line text
assert.equal(utf16Index('a\tb😀c',5),5)
assert.equal(utf16Index('a\tb😀c',6),6) // line end
assert.equal(utf16Index('a\tb😀c',7),null)
assert.equal(utf16Index('x',0),null)
assert.equal(utf16Index(null,1),null)
assert.deepEqual([...utf16Columns('a😀日b',[1,2,3,4,5,6])],[[1,0],[2,1],[3,3],[4,4],[5,5]])
const longLine='😀'.repeat(20000)
const dense=lineSegments(longLine,1,Array.from({length:2000},(_,i)=>({id:String(i),layer:'search',
  span:{startLine:1,endLine:1,startColumn:i*5+1,endColumn:i*5+2}})))
assert.equal(dense.diagnostics.length,0)
assert.equal(dense.segments.map(s=>s.text).join(''),longLine)
assert.equal(dense.segments.filter(s=>s.ids.length).length,2000)

// lineSegments: layers per segment, primary wins, secondary/search stay unranked
const ls=lineSegments('a😀bcd',1,[
  {id:'p',layer:'primary',span:{startLine:1,startColumn:2,endLine:1,endColumn:4}},
  {id:'s',layer:'secondary',span:{startLine:1,startColumn:3,endLine:1,endColumn:5}},
  {id:'f',layer:'search',span:{startLine:1,startColumn:3,endLine:1,endColumn:5}}])
assert.equal(ls.segments.map(s=>s.text).join(''),'a😀bcd')
assert.deepEqual(ls.segments.map(s=>[s.text,s.top]),[['a',null],['😀',"primary"],['b','primary'],['c',null],['d',null]])
assert.deepEqual(ls.segments[3].layers,['secondary','search'])
assert.equal(ls.segments[3].top,null)
// range outside the line is a diagnostic, not clamped
const lsBad=lineSegments('ab',1,[{id:'x',layer:'primary',span:{startLine:1,startColumn:2,endLine:1,endColumn:9}}])
assert.deepEqual(lsBad.diagnostics,[{id:'x',code:'range-invalid'}])
assert.ok(lsBad.segments.every(s=>s.layers.length===0))

// Different file versions: a span valid in one version is a diagnostic in another
const v1=createSourceMap(enc('abcdef\n'));const v2=createSourceMap(enc('ab\n'))
const sp={startLine:1,startColumn:3,endLine:1,endColumn:6}
assert.equal(resolveSpan(v1,sp).ok,true)
assert.equal(resolveSpan(v2,sp).diagnostic.code,'position-out-of-range')
assert.equal(resolveSpan(v2,{startByte:4,endByte:5}).diagnostic.code,'offset-out-of-range')

// Folding seam wired to the real sv-folding module
const fold=await import('../viewer/rendering/sv-folding.mjs')
const ranges=new Map([[10,30],[12,20],[40,50]])
assert.deepEqual(fold.revealFoldedLine(ranges,25),[10])
assert.deepEqual([...ranges.keys()],[12,40])
assert.deepEqual(fold.revealFoldedLine(ranges,15),[12])
assert.deepEqual(fold.revealFoldedLine(ranges,10),[]) // fold header is visible
assert.deepEqual(fold.revealFoldedLine(ranges,0),[])
assert.deepEqual(fold.revealFoldedLine(ranges,NaN),[])
assert.deepEqual(fold.revealFoldedLine(ranges,1e9),[])
assert.deepEqual([...ranges.keys()],[40])
assert.deepEqual(fold.revealFoldedLine(null,5),[])

console.log('rtl_viewer_coordinates: ok')
