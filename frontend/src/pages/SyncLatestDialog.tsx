import { useState } from 'react'
import { http } from '@/api/client'
import { Button } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import type { SyncLatestResult } from '@/types/api'
import { useAppStore } from '@/stores/appStore'

type Stage = 'pending' | 'running' | 'success' | 'failed' | 'skipped'
type UpdateItem = {
  code: string
  name?: string
  sync: Stage
  strategy: Stage
  error?: string
}

const stageLabels: Record<Stage, string> = {
  pending: '等待中', running: '进行中', success: '已完成', failed: '失败', skipped: '已跳过',
}

function stageClass(stage: Stage) {
  if (stage === 'running') return 'text-indigo-600'
  if (stage === 'success') return 'text-emerald-600'
  if (stage === 'failed') return 'text-rose-600'
  return 'text-slate-400'
}

/** 逐股同步日线后重算极值策略，按真实请求阶段展示进度。 */
export default function SyncLatestDialog({
  open,
  codes,
  onClose,
  onChanged,
}: {
  open: boolean
  codes: string[]
  onClose: () => void
  onChanged: () => void
}) {
  const [running, setRunning] = useState(false)
  const [err, setErr] = useState('')
  const [items, setItems] = useState<UpdateItem[]>([])
  const [finished, setFinished] = useState(false)

  const completed = items.filter((item) => item.sync === 'failed' || item.strategy === 'success' || item.strategy === 'failed').length
  const success = items.filter((item) => item.strategy === 'success').length

  function close() {
    if (running) return
    setErr('')
    setItems([])
    setFinished(false)
    onClose()
  }

  async function run() {
    if (running || codes.length === 0) return
    const selected = [...codes]
    setRunning(true)
    setErr('')
    setFinished(false)
    setItems(selected.map((code) => ({ code, sync: 'pending', strategy: 'pending' })))
    function update(code: string, changes: Partial<UpdateItem>) {
      setItems((current) => current.map((item) => item.code === code ? { ...item, ...changes } : item))
    }
    try {
      for (const code of selected) {
        update(code, { sync: 'running' })
        try {
          const result = await http.post<SyncLatestResult>('/watchlist/sync-latest', { codes: [code] })
          const synced = result.items.find((item) => item.code === code)
          if (!synced) throw new Error('未返回该股票的同步结果')
          if (synced.error) throw new Error(synced.error)
          update(code, { name: synced.name, sync: 'success', strategy: 'running' })
        } catch (e) {
          update(code, { sync: 'failed', strategy: 'skipped', error: `日线同步失败：${(e as Error).message}` })
          continue
        }
        try {
          await http.post(`/strategies/extreme_value/calculate/${code}`)
          void useAppStore.getState().refreshReminderCount()
          update(code, { strategy: 'success' })
        } catch (e) {
          update(code, { strategy: 'failed', error: `极值策略更新失败：${(e as Error).message}` })
        }
      }
      setFinished(true)
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setRunning(false)
      onChanged()
    }
  }

  return (
    <Modal open={open} title="更新数据" onClose={close} width={600}>
      <div aria-live="polite" className="text-sm text-slate-600">
        {finished
          ? `更新完成：成功 ${success} 只，失败 ${items.length - success} 只。`
          : running
            ? `正在更新，已完成 ${completed} / ${items.length} 只。`
            : `将更新所选 ${codes.length} 只股票的日线，并在每只同步成功后重算极值策略。`}
      </div>
      {items.length > 0 && (
        <>
          <progress aria-label="更新进度" value={completed} max={items.length} className="mt-3 h-2 w-full accent-indigo-600" />
          <div className="mt-3 max-h-80 overflow-y-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-slate-400">
                <tr><th className="pb-2 font-medium">股票</th><th className="pb-2 font-medium">日线同步</th><th className="pb-2 font-medium">极值策略</th></tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.code} className="border-t border-slate-100 align-top">
                    <td className="py-2 pr-3">
                      <div className="text-slate-700">{item.name || item.code}</div>
                      {item.name && <div className="text-xs text-slate-400">{item.code}</div>}
                      {item.error && <p role="alert" className="mt-1 break-words text-xs text-rose-600">{item.error}</p>}
                    </td>
                    <td className={`whitespace-nowrap py-2 pr-3 ${stageClass(item.sync)}`}>{stageLabels[item.sync]}</td>
                    <td className={`whitespace-nowrap py-2 ${stageClass(item.strategy)}`}>{stageLabels[item.strategy]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {err && <p className="mt-3 text-sm text-rose-500" role="alert">{err}</p>}
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="outline" disabled={running} onClick={close}>
          {finished || err ? '关闭' : '取消'}
        </Button>
        {!finished && !err && (
          <Button loading={running} disabled={codes.length === 0} onClick={() => void run()}>
            确认
          </Button>
        )}
      </div>
    </Modal>
  )
}
