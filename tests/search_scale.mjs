// Opt-in Worker search profile: node tests/search_scale.mjs [count].
import {createRequirementSearch, searchRequirements} from '../viewer/services/requirement-search.mjs'
import {performance} from 'node:perf_hooks'

const count = Number(process.argv[2] || 1_000_000)
const rows = Array.from({length: count}, (_, i) => ({
  id: `REQ-FIFO-${String(i).padStart(7, '0')}`,
  title: `Synthetic requirement ${i === count - 1 ? 'TerminalNode' : i}`,
}))
const search = createRequirementSearch(rows, true)
const query = `REQ-FIFO-${String(Math.floor(count * 0.9)).padStart(7, '0')}`
const start = performance.now()
const hits = search(query)
const prefixMs = performance.now() - start
if (!hits.length || hits.length > 100 || !hits[0].id.startsWith(query))
  throw Error('ID prefix results are invalid')

const name = 'terminalnode'
const nameStart = performance.now()
const named = await searchRequirements(rows, name, true)
const nameMs = performance.now() - nameStart
if (named.length !== 1 || named[0].id !== rows.at(-1).id)
  throw Error('Name substring results are invalid')
const phrase = await searchRequirements(rows, 'terminalnode', true)
if (phrase.length !== 1 || phrase[0].id !== rows.at(-1).id)
  throw Error('Multi-term title results are invalid')
const canceled = await searchRequirements(rows, 'synthetic no-such-term', true, () => false)
if (canceled !== null) throw Error('Superseded search was not canceled')
console.log(`rows=${count} id_prefix_ms=${prefixMs.toFixed(3)} title_substring_ms=${nameMs.toFixed(2)} prefix_hits=${hits.length}`)
