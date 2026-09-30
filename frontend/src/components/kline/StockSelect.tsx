// 股票切换下拉（顶部工具条用）：展示当前标的，展开后支持名称/代码即时过滤。
import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Search } from 'lucide-react'
import { Badge } from '@/components/ui/primitives'
import { splitCode } from '@/lib/format'

export interface StockOption {
  code: string
  name: string
  market: string
}

const marketTone = (m: string) => (m === 'SH' ? 'info' : m === 'SZ' ? 'ok' : 'idle')

interface Props {
  stocks: StockOption[]
  value: string | null
  onChange: (code: string) => void
  loading?: boolean
  /** 展示在按钮右侧的计数文案，如 '6 只已采集' */
  hint?: string
}

export default function StockSelect({ stocks, value, onChange, loading, hint }: Props) {
  const [open, setOpen] = useState(false)
  const [kw, setKw] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const selected = stocks.find((s) => s.code === value) ?? null

  const filtered = useMemo(() => {
    const q = kw.trim().toLowerCase()
    if (!q) return stocks
    return stocks.filter((s) => {
      const { num } = splitCode(s.code)
      return (
        s.name.toLowerCase().includes(q) ||
        num.includes(q) ||
        s.code.toLowerCase().includes(q)
      )
    })
  }, [stocks, kw])

  /* 点击外部关闭 */
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  function toggle() {
    const next = !open
    setOpen(next)
    if (next) {
      setKw('')
      requestAnimationFrame(() => inputRef.current?.focus())
    }
  }

  function pick(code: string) {
    onChange(code)
    setOpen(false)
    setKw('')
  }

  const disabled = loading || stocks.length === 0

  return (
    <div ref={boxRef} className="relative">
      <button
        type="button"
        onClick={toggle}
        disabled={disabled}
        className="flex w-[320px] items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm transition-colors hover:border-indigo-400 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {loading && !selected ? (
          <span className="text-slate-400">加载中...</span>
        ) : selected ? (
          <>
            <span className="max-w-[120px] truncate font-semibold text-slate-800">
              {selected.name}
            </span>
            <span className="font-mono text-xs text-slate-400">
              {splitCode(selected.code).num}
            </span>
            {selected.market && <Badge tone={marketTone(selected.market)}>{selected.market}</Badge>}
          </>
        ) : (
          <span className="text-slate-400">选择股票</span>
        )}
        <span className="flex-1" />
        {hint && <span className="text-[11px] text-slate-400">{hint}</span>}
        <ChevronDown
          className={`h-4 w-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open && (
        <div className="absolute left-0 top-full z-30 mt-1.5 w-[340px] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
          {/* 过滤输入 */}
          <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2.5">
            <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            <input
              ref={inputRef}
              value={kw}
              onChange={(e) => setKw(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') setOpen(false)
                if (e.key === 'Enter' && filtered.length > 0) pick(filtered[0].code)
              }}
              placeholder="搜索名称 / 代码"
              className="w-full bg-transparent text-sm outline-none placeholder:text-slate-300"
            />
          </div>
          {/* 标的列表 */}
          <div className="max-h-80 overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-slate-400">无匹配标的</div>
            ) : (
              filtered.map((s) => {
                const active = s.code === value
                return (
                  <button
                    key={s.code}
                    type="button"
                    onClick={() => pick(s.code)}
                    className={`flex w-full items-center gap-2 px-3 py-2 text-left text-sm transition-colors ${
                      active ? 'bg-indigo-50' : 'hover:bg-slate-50'
                    }`}
                  >
                    <span className="max-w-[140px] truncate font-medium text-slate-800">
                      {s.name}
                    </span>
                    <span className="font-mono text-xs text-slate-400">
                      {splitCode(s.code).num}
                    </span>
                    {s.market && <Badge tone={marketTone(s.market)}>{s.market}</Badge>}
                    <span className="flex-1" />
                    {active && <Check className="h-3.5 w-3.5 text-indigo-500" />}
                  </button>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
