import { useCallback, useEffect, useState } from 'react'
import { Check, RefreshCw, Save } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button, Card } from '@/components/ui/primitives'
import type { StrategyItem } from '@/types/api'

function formatConfig(config: Record<string, unknown>) {
  return JSON.stringify(config, null, 2)
}

export default function Strategies() {
  const [items, setItems] = useState<StrategyItem[]>([])
  const [selectedKey, setSelectedKey] = useState('')
  const [draft, setDraft] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const selected = items.find((item) => item.strategy_key === selectedKey)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await http.get<StrategyItem[]>('/strategies')
      setItems(result)
      const current = result.find((item) => item.strategy_key === selectedKey) ?? result[0]
      if (current) {
        setSelectedKey(current.strategy_key)
        setDraft(formatConfig(current.config))
        setEnabled(current.enabled)
      }
      setError('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }, [selectedKey])

  useEffect(() => {
    void load()
  }, [load])

  function select(item: StrategyItem) {
    setSelectedKey(item.strategy_key)
    setDraft(formatConfig(item.config))
    setEnabled(item.enabled)
    setMessage('')
    setError('')
  }

  async function save() {
    if (!selected) return
    let config: Record<string, unknown>
    try {
      config = JSON.parse(draft) as Record<string, unknown>
      if (!config || Array.isArray(config) || typeof config !== 'object') throw new Error('必须是 JSON 对象')
    } catch (err) {
      setError(`配置 JSON 无效：${(err as Error).message}`)
      return
    }
    setSaving(true)
    try {
      const updated = await http.put<StrategyItem>(`/strategies/${selected.strategy_key}`, { enabled, config })
      setItems((current) => current.map((item) => (item.strategy_key === updated.strategy_key ? updated : item)))
      setDraft(formatConfig(updated.config))
      setMessage('已保存')
      setError('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  function updateField(key: string, value: string) {
    try {
      const config = JSON.parse(draft) as Record<string, unknown>
      config[key] = Number(value)
      setDraft(formatConfig(config))
    } catch {
      setError('当前配置 JSON 无效，请先修复后再编辑字段')
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-slate-800">策略配置</h1>
          <p className="mt-1 text-sm text-slate-400">每个策略独立解析自己的 JSON 配置，中心统一管理启用状态与更新时间。</p>
        </div>
        <Button variant="outline" onClick={() => void load()} disabled={loading} title="刷新">
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} /> 刷新
        </Button>
      </div>

      {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-5 py-3 text-sm text-rose-600">{error}</div>}
      {message && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-5 py-3 text-sm text-emerald-600"><Check className="mr-1 inline h-4 w-4" />{message}</div>}

      <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
        <Card title="策略列表">
          <div className="space-y-1">
            {items.map((item) => (
              <button key={item.strategy_key} type="button" onClick={() => select(item)} className={`w-full rounded-lg px-3 py-3 text-left transition-colors ${item.strategy_key === selectedKey ? 'bg-indigo-50 text-indigo-700' : 'hover:bg-slate-50'}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{item.display_name}</span>
                  <Badge tone={item.enabled ? 'ok' : 'idle'}>{item.enabled ? '启用' : '停用'}</Badge>
                </div>
                <div className="mt-1 truncate text-xs text-slate-400">{item.strategy_key}</div>
              </button>
            ))}
            {items.length === 0 && <div className="py-8 text-center text-sm text-slate-400">暂无策略配置</div>}
          </div>
        </Card>

        <Card title={selected?.display_name ?? '选择策略'} extra={selected && <span className="text-xs text-slate-400">更新于 {selected.updated_at}</span>}>
          {selected ? (
            <div className="space-y-4">
              <div className="rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-600">
                <div>{selected.description}</div>
                <div className="mt-2 text-xs text-slate-400">{selected.documentation}</div>
              </div>
              <label className="flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-700">
                <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-600" />
                启用策略
              </label>
              {selected.editor_template === 'extreme_value' ? (
                <div className="space-y-3">
                  {selected.fields.map((field) => {
                    const value = selected.config[field.key]
                    let currentValue = value
                    try {
                      currentValue = (JSON.parse(draft) as Record<string, unknown>)[field.key]
                    } catch {
                      currentValue = value
                    }
                    return (
                      <label key={field.key} className="block">
                        <span className="text-sm font-medium text-slate-700">{field.label}</span>
                        <span className="mt-1 block text-xs text-slate-400">{field.description}</span>
                        <input type="number" step="0.01" value={String(currentValue ?? '')} onChange={(event) => updateField(field.key, event.target.value)} className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums outline-none ring-indigo-500 focus:ring-2" />
                      </label>
                    )
                  })}
                  <details className="rounded-lg border border-slate-200 p-3">
                    <summary className="cursor-pointer text-xs font-medium text-slate-500">查看 JSON</summary>
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-3 font-mono text-xs leading-5 text-slate-100">{draft}</pre>
                  </details>
                </div>
              ) : (
                <div>
                  <label htmlFor="strategy-config" className="mb-2 block text-sm font-medium text-slate-700">策略值（JSON）</label>
                  <textarea id="strategy-config" value={draft} onChange={(event) => setDraft(event.target.value)} spellCheck={false} className="min-h-[300px] w-full rounded-lg border border-slate-300 bg-slate-950 p-4 font-mono text-sm leading-6 text-slate-100 outline-none ring-indigo-500 focus:ring-2" />
                  <p className="mt-2 text-xs text-slate-400">编辑器模板：{selected.editor_template}。后续策略插件可提供专属字段模板；未提供时使用 JSON 编辑器。</p>
                </div>
              )}
              <div className="flex justify-end"><Button onClick={() => void save()} loading={saving}><Save className="h-4 w-4" /> 保存配置</Button></div>
            </div>
          ) : <div className="py-12 text-center text-sm text-slate-400">加载策略配置中...</div>}
        </Card>
      </div>
    </div>
  )
}
