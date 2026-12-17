// Append bounded batches so input and scrolling can run between frames.
export function appendFrameBatches(items, append, isCurrent, nextFrame = requestAnimationFrame, size = 20) {
  if (!Number.isInteger(size) || size < 1) throw RangeError('Invalid batch size')
  return new Promise((resolve, reject) => {
    let offset = 0
    function step() {
      if (!isCurrent()) { resolve(false); return }
      try {
        const end = Math.min(offset + size, items.length)
        if (end > offset) append(items.slice(offset, end))
        offset = end
        if (offset === items.length) resolve(true)
        else nextFrame(step)
      } catch (error) { reject(error) }
    }
    step()
  })
}
