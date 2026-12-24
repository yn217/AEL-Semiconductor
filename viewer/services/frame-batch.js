// Append bounded batches so input and scrolling can run between frames.
export function appendFrameBatches(items, append, isCurrent, nextFrame = requestAnimationFrame,
  size = 80, now = () => performance.now()) {
  if (!Number.isInteger(size) || size < 1) throw RangeError('Invalid batch size')
  return new Promise((resolve, reject) => {
    let offset = 0, batchSize = Math.min(20, size)
    function step() {
      if (!isCurrent()) { resolve(false); return }
      try {
        const started = now()
        const end = Math.min(offset + batchSize, items.length)
        if (end > offset) append(items.slice(offset, end))
        offset = end
        if (!isCurrent()) { resolve(false); return }
        // Small initial batches protect input responsiveness. Grow while
        // construction is cheap and shrink after an expensive append.
        const elapsed = now() - started
        if (elapsed < 3) batchSize = Math.min(size, batchSize * 2)
        else if (elapsed > 6) batchSize = Math.max(1, Math.floor(batchSize / 2))
        if (offset === items.length) resolve(true)
        else nextFrame(step)
      } catch (error) { reject(error) }
    }
    step()
  })
}
