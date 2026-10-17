// klinecharts 封装：按需 applyNewData，主图叠加 MA，副图 VOL/MACD/KDJ/RSI 切换。
// 生命周期：挂载 init + 样式 + 十字光标订阅 + ResizeObserver；卸载 dispose。
// 约定：烛体与涨跌文本同色（红涨 #ef232a / 绿跌 #14b143），浅色看盘主题。
import { useEffect, useRef, useState } from 'react'
import {
  init,
  dispose,
  ActionType,
  YAxisType,
  type Chart,
  type KLineData,
  type DeepPartial,
  type Styles,
} from 'klinecharts'
import type { ChartBar } from '@/lib/kline'

export const UP_COLOR = '#ef232a'
export const DOWN_COLOR = '#14b143'

/** 浅色主题（未覆盖项沿用 klinecharts 默认浅色样式） */
const LIGHT_STYLES: DeepPartial<Styles> = {
  grid: {
    horizontal: { color: '#edf0f3' },
    vertical: { color: '#f5f7f9' },
  },
  candle: {
    bar: {
      upColor: UP_COLOR,
      downColor: DOWN_COLOR,
      noChangeColor: '#9aa3ad',
      upBorderColor: UP_COLOR,
      downBorderColor: DOWN_COLOR,
      noChangeBorderColor: '#9aa3ad',
      upWickColor: UP_COLOR,
      downWickColor: DOWN_COLOR,
      noChangeWickColor: '#9aa3ad',
    },
    priceMark: {
      last: {
        show: true,
        upColor: UP_COLOR,
        downColor: DOWN_COLOR,
        noChangeColor: '#9aa3ad',
        text: { show: true, color: '#ffffff', size: 11 },
      },
    },
  },
  indicator: {
    ohlc: { upColor: UP_COLOR, downColor: DOWN_COLOR, noChangeColor: '#9aa3ad' },
  },
  xAxis: { tickText: { color: '#97a1ad' } },
  yAxis: { tickText: { color: '#97a1ad' } },
  separator: { color: '#e8ebef' },
}

export type SubIndicator = 'VOL' | 'MACD' | 'KDJ' | 'RSI'

interface Props {
  /** 当前周期下要展示的 K 线（升序） */
  data: ChartBar[]
  /** 主图均线周期，如 [5, 10, 20, 60]；空数组=不叠加 */
  mas?: number[]
  /** 副图指标；null=关闭副图 */
  sub?: SubIndicator | null
  /** 十字光标移动回调（离开图形时为 null），可用于顶部行情联动 */
  onCrosshair?: (bar: ChartBar | null) => void
}

export default function KLineChart({
  data,
  mas = [5, 10, 20, 60],
  sub = 'VOL',
  onCrosshair,
}: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const [chart, setChart] = useState<Chart | null>(null)
  // 最新回调引用（避免每次渲染重订阅）
  const cbRef = useRef(onCrosshair)
  cbRef.current = onCrosshair

  /* 初始化 */
  useEffect(() => {
    const el = hostRef.current
    if (!el) return
    const c = init(el, { locale: 'zh-CN' })
    if (!c) return
    c.setStyles(LIGHT_STYLES)
    c.subscribeAction(ActionType.OnCrosshairChange, (payload?: unknown) => {
      const kd = (payload as { kLineData?: KLineData } | undefined)?.kLineData
      cbRef.current?.(kd ? (kd as unknown as ChartBar) : null)
    })
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el)
    setChart(c)
    return () => {
      ro.disconnect()
      dispose(c)
      setChart(null)
    }
  }, [])

  /* 换数据：整组替换 + 停在最新一根，清空十字光标 */
  useEffect(() => {
    if (!chart) return
    chart.applyNewData(data as KLineData[], false, () => {
      chart.setStyles({ yAxis: { type: YAxisType.Normal } })
    })
    cbRef.current?.(null)
    if (data.length > 0) {
      chart.setOffsetRightDistance(24)
      chart.scrollToRealTime(0)
    }
  }, [chart, data])

  const masKey = mas.join(',')
  useEffect(() => {
    if (!chart) return
    const params = masKey ? masKey.split(',').map(Number) : []
    if (params.length > 0) {
      if (chart.getIndicatorByPaneId('candle_pane', 'MA')) {
        chart.overrideIndicator({ name: 'MA', calcParams: params }, 'candle_pane')
      } else {
        chart.createIndicator({ name: 'MA', calcParams: params }, false, { id: 'candle_pane' })
      }
    } else {
      chart.removeIndicator('candle_pane', 'MA')
    }
    chart.setStyles({ yAxis: { type: YAxisType.Normal } })
  }, [chart, masKey])

  useEffect(() => {
    if (!chart) return
    chart.removeIndicator('sub_pane')
    if (sub) {
      chart.createIndicator(sub, false, {
        id: 'sub_pane',
        height: 140,
        minHeight: 60,
        dragEnabled: false,
      })
    } else {
      chart.removeIndicator('sub_pane')
    }
    chart.setStyles({ yAxis: { type: YAxisType.Normal } })
  }, [chart, sub])

  return <div ref={hostRef} className="h-full w-full" />
}
