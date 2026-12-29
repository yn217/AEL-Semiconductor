// Independent decimal-product oracle for the fixed six-domain benchmark fixture.
export function verifyScaleRow(row, domains, index) {
  if (domains.length !== 6 || row.index !== index) throw Error('row index or domain count')
  const digits = domains.map((_, i) => Math.floor(index / 10 ** (5 - i)) % 10)
  if (domains.some((name, i) => row.assignments[name] !== digits[i])) throw Error('assignment mismatch')
  const defined = digits[0] === 1 && digits[1] === 2
  const state = defined ? 'DEFINED' : 'UNDEFINED_CANDIDATE'
  const out = row.outputs[0]
  if (row.rowState !== state || out?.target !== 'out' || out.definitionState !== state ||
      out.value !== (defined ? 1 : null)) throw Error('output mismatch')
  return [...digits.map(String), defined ? '1' : state, state, 'UNTESTED', 'PENDING']
}
