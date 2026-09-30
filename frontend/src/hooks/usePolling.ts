import { useEffect, useRef, useState } from 'react'

// 通用轮询 hook：立即执行一次，之后每 interval 毫秒轮询 fetchFn
export function usePolling<T>(fetchFn: () => Promise<T>, interval: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const savedFn = useRef(fetchFn)

  useEffect(() => {
    savedFn.current = fetchFn
  }, [fetchFn])

  useEffect(() => {
    let cancelled = false

    const tick = async () => {
      try {
        const result = await savedFn.current()
        if (!cancelled) setData(result)
      } catch (e) {
        if (!cancelled) setError(e as Error)
      }
    }

    tick()
    const timer = setInterval(tick, interval)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [interval])

  return { data, error }
}
