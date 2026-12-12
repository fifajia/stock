import { useCallback, useEffect, useState } from 'react'
import { Check, RefreshCw, Save } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button, Card } from '@/components/ui/primitives'
import type { StrategyItem } from '@/types/api'
import { useAuthStore } from '@/stores/authStore'

const extremeLabels: Record<string, string> = {
  initial_high_multiple: '初始上涨倍数',
  cycle_reset_drop_percent: '周期重置区间回撤（%）',
  interval_percent: '阶段高低点识别阈值（%）',
  warning_drop_percent: '止损区间回撤（%）',
  rebuy_rise_percent: '沪深主板再买入涨幅（%）',
  rebuy_rise_percent_growth: '创业板、科创板再买入涨幅（%）',
}

function formatConfig(item: StrategyItem) {
  return JSON.stringify(Object.fromEntries(Object.entries(item.params).map(([key, param]) => [key, param.value])), null, 2)
}

export default function Strategies() {
  const canOperate = useAuthStore((state) => state.user?.role === 'operator')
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
        setDraft(formatConfig(current))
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
    setDraft(formatConfig(item))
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
      const updated = await http.put<StrategyItem>(`/strategies/${selected.strategy_key}`, { enabled, params: config })
      setItems((current) => current.map((item) => (item.strategy_key === updated.strategy_key ? updated : item)))
      setDraft(formatConfig(updated))
      setMessage('已保存；请到股票分析页点击“手工计算”，使用新参数更新结果。')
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
      config[key] = value === '' ? null : Number(value)
      setDraft(JSON.stringify(config, null, 2))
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
                  <span className="font-medium">{item.strategy_name}</span>
                  <Badge tone={item.enabled ? 'ok' : 'idle'}>{item.enabled ? '启用' : '停用'}</Badge>
                </div>
                <div className="mt-1 truncate text-xs text-slate-400">{item.strategy_key}</div>
              </button>
            ))}
            {items.length === 0 && <div className="py-8 text-center text-sm text-slate-400">暂无策略配置</div>}
          </div>
        </Card>

        <Card title={selected?.strategy_name ?? '选择策略'} extra={selected && <span className="text-xs text-slate-400">更新于 {selected.updated_at}</span>}>
          {selected ? (
            <div className="space-y-4">
              <div className="rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-600">
                <div>{selected.description}</div>
                {selected.strategy_key === 'extreme_value' && <p className="mt-2">正式起点或创新低后，突破起点低价的2.2倍前只跟踪新低，不识别高点或判断回撤、买卖；突破后即可启用，不附加交易日等待。</p>}
              </div>
              <label className="flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-700">
                <input type="checkbox" disabled={!canOperate} checked={enabled} onChange={(event) => setEnabled(event.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-600" />
                启用策略
              </label>
              {selected.strategy_key === 'extreme_value' ? (
                <div className="space-y-3">
                  {Object.entries(selected.params).map(([key, param]) => {
                    const values = JSON.parse(draft) as Record<string, unknown>
                    return (
                      <label key={key} className="block">
                        <span className="text-sm font-medium text-slate-700">{extremeLabels[key] ?? key}</span>
                        <span className="mt-1 block text-xs text-slate-400">{param.description}</span>
                        <input type="number" disabled={!canOperate} step="any" value={String(values[key] ?? '')} onChange={(event) => updateField(key, event.target.value)} className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums outline-none ring-indigo-500 focus:ring-2" />
                        <span className="mt-1 block text-xs text-slate-400">默认值：{param.default}；下界：{param.min ?? '无限制'}；上界：{param.max ?? '无限制'}</span>
                      </label>
                    )
                  })}
                  <p className="text-xs text-slate-400">从2009年首根有效行情寻找低价起点，未突破2.2倍不划周期；突破后以最近起点低价日确认周期，持续更新高点和40%警戒线。75%回撤结束周期，再次突破倍数才确认下一周期。起点调整不代表买入，空仓按再买入条件恢复持仓，无20日等待。保存后请手工重算；回测不生成交易提醒。</p>
                  <details className="rounded-lg border border-slate-200 p-3">
                    <summary className="cursor-pointer text-xs font-medium text-slate-500">查看参数模板</summary>
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-3 font-mono text-xs leading-5 text-slate-100">{JSON.stringify({
                      strategy_key: selected.strategy_key,
                      strategy_name: selected.strategy_name,
                      description: selected.description,
                      params: Object.fromEntries(Object.entries(selected.params).map(([key, param]) => [key, { ...param, value: (JSON.parse(draft) as Record<string, unknown>)[key] }])),
                    }, null, 2)}</pre>
                  </details>
                </div>
              ) : <div className="py-4 text-sm text-slate-400">该策略的参数与表单尚未实现。</div>}
              <div className="flex justify-end"><Button disabled={!canOperate} onClick={() => void save()} loading={saving}><Save className="h-4 w-4" /> 保存配置</Button></div>
            </div>
          ) : <div className="py-12 text-center text-sm text-slate-400">加载策略配置中...</div>}
        </Card>
      </div>
    </div>
  )
}
