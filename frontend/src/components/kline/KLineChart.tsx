// klinecharts 封装：按需 applyNewData，主图叠加 MA，副图 VOL/MACD/KDJ/RSI 切换。
// 生命周期：挂载 init + 样式 + 十字光标订阅 + ResizeObserver；卸载 dispose。
// 约定：烛体与涨跌文本同色（红涨 #ef232a / 绿跌 #14b143），浅色看盘主题。
import { useEffect, useRef, useState } from 'react'
import {
  init,
  dispose,
  TooltipShowRule,
  TooltipShowType,
  CandleTooltipRectPosition,
  YAxisType,
  YAxisPosition,
  LineType,
  DomPosition,
  ActionType,
  registerIndicator,
  registerOverlay,
  type Chart,
  type KLineData,
  type DeepPartial,
  type Styles,
  type CandleTooltipCustomCallbackData,
} from 'klinecharts'
import { fmtTsDate, fmtHands, fmtPrice, fmtChg, fmtPct, UP_COLOR, DOWN_COLOR, EXTREME_EVENT_COLORS, TRADE_SIGNAL_MARKS, type ChartBar } from '@/lib/kline'
import type { ExtremeEvent, ExtremeResult } from '@/types/api'

registerOverlay({
  name: 'extremePeriodBoundary', totalStep: 1,
  needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
  createPointFigures: ({ coordinates, bounding }) => {
    const point = coordinates[0]
    if (!point) return []
    return [{
      type: 'line',
      attrs: { coordinates: [{ x: point.x, y: 0 }, { x: point.x, y: bounding.height }] },
      styles: { style: LineType.Dashed, color: '#64748b', size: 1, dashedValue: [5, 4] },
      ignoreEvent: true,
    }]
  },
})

registerOverlay({
  name: 'extremePeriodLabel', totalStep: 1,
  needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
  createPointFigures: ({ coordinates, bounding, overlay }) => {
    const [start, end] = coordinates
    if (!start || !end || end.x < 0 || start.x >= bounding.width) return []
    return [{
      type: 'text',
      attrs: { x: Math.max(start.x + 4, 4), y: 32, text: overlay.extendData.label },
      styles: { color: '#334155', size: 12, backgroundColor: '#ffffff', borderColor: '#cbd5e1' },
      ignoreEvent: true,
    }]
  },
})

const EXTREME_LEVELS_INDICATOR = 'extremeLevels'
type ExtremeLevels = { high: number; threshold: number; resetThreshold: number; resetPercent: number }

const extremeLevelLines = [
  { key: 'high', label: '高点线', color: UP_COLOR },
  { key: 'threshold', label: '警戒线', color: '#d97706' },
  { key: 'resetThreshold', label: '结束线', color: '#7c3aed' },
] as const

registerIndicator<Partial<ExtremeLevels>>({
  name: EXTREME_LEVELS_INDICATOR,
  // 辅助线仅自定义绘制，不注册数值图形，避免参与主图纵轴范围计算。
  figures: [],
  calc: (_, indicator) => indicator.extendData,
  createTooltipDataSource: () => ({ name: '', calcParamsText: '', icons: [], values: [] }),
  draw: ({ ctx, indicator, visibleRange, bounding, xAxis, yAxis }) => {
    const { result } = indicator
    const from = Math.max(0, visibleRange.realFrom)
    const to = Math.min(result.length, visibleRange.to)
    ctx.lineWidth = 2
    ctx.font = '11px sans-serif'
    ctx.textBaseline = 'bottom'
    ctx.setLineDash([8, 3])
    for (let start = from; start < to;) {
      const levels = result[start]
      let end = start + 1
      while (end < to && result[end] === levels) end++
      const left = Math.max(0, xAxis.convertToPixel(start))
      const right = Math.min(bounding.width, xAxis.convertToPixel(end))
      for (const line of extremeLevelLines) {
        const price = levels?.[line.key]
        if (price === undefined || right <= left) continue
        const y = yAxis.convertToPixel(price)
        if (y < 0 || y > bounding.height) continue
        ctx.strokeStyle = ctx.fillStyle = line.color
        ctx.globalAlpha = 0.85
        ctx.beginPath()
        ctx.moveTo(left, y)
        ctx.lineTo(right, y)
        ctx.stroke()
        ctx.globalAlpha = 0.8
        const label = (line.key === 'resetThreshold' ? levels?.resetPercent + '%' : '') + line.label + ' ' + fmtPrice(price)
        if (right - left > ctx.measureText(label).width + 8) ctx.fillText(label, left + 4, y - 4)
      }
      start = end
    }
    return true
  },
})

function eventTime(day: string) {
  const [year, month, date] = day.split('-').map(Number)
  return new Date(year, month - 1, date).getTime()
}

registerOverlay({
  name: 'extremePoint', totalStep: 1,
  needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
  createPointFigures: ({ coordinates, bounding, overlay }) => {
    if (!coordinates.length) return []
    const position = coordinates[0]
    const { color, lane, above, priceLabel, signal, triangle, hollow } = overlay.extendData
    const offset = 14 * (lane + 1)
    const y = Math.max(7, Math.min(position.y + (above ? -offset : offset), bounding.height - 7))
    if (signal) {
      return [{
        type: 'text',
        attrs: { x: position.x, y, text: signal, align: 'center', baseline: 'middle' },
        styles: { color: '#ffffff', size: 11, weight: 'bold', paddingLeft: 3, paddingRight: 3, borderRadius: 3, backgroundColor: color },
      }]
    }
    const dot = triangle ? {
      type: 'polygon',
      attrs: { coordinates: [{ x: position.x, y: y - 6 }, { x: position.x - 6, y: y + 5 }, { x: position.x + 6, y: y + 5 }] },
      styles: { style: 'fill', color },
    } : { type: 'circle', attrs: { x: position.x, y, r: 5 }, styles: {
      style: hollow ? 'stroke' : 'fill', color, borderColor: color, borderSize: 2,
    } }
    if (!priceLabel || position.x < 0 || position.x > bounding.width) return [dot]

    const labelOnLeft = position.x + priceLabel.length * 7 + 10 > bounding.width
    return [dot, {
      type: 'text',
      attrs: { x: position.x + (labelOnLeft ? -8 : 8), y, text: priceLabel, align: labelOnLeft ? 'right' : 'left', baseline: 'middle' },
      styles: { color, size: 11, paddingLeft: 2, paddingRight: 2, backgroundColor: 'rgba(255,255,255,0.9)' },
    }]
  },
})


/** 浅色主题（未覆盖项沿用 klinecharts 默认浅色样式） */
const LIGHT_STYLES: DeepPartial<Styles> = {
  grid: {
    horizontal: { color: '#edf0f3' },
    vertical: { color: '#f5f7f9' },
  },
  candle: {
    tooltip: {
      showRule: TooltipShowRule.FollowCross,
      showType: TooltipShowType.Rect,
      rect: { position: CandleTooltipRectPosition.Pointer, color: '#ffffff', borderColor: '#e2e8f0', borderRadius: 6 },
      text: { color: '#334155', size: 12 },
      custom: ({ current, prev }: CandleTooltipCustomCallbackData) => {
        const change = prev ? current.close - prev.close : null
        const color = change == null || change === 0 ? '#334155' : change > 0 ? UP_COLOR : DOWN_COLOR
        return [
          { title: '时间', value: fmtTsDate(current.timestamp) },
          ...[['开盘', current.open], ['收盘', current.close], ['最高', current.high], ['最低', current.low]].map(([title, value]) => ({ title: String(title), value: { text: fmtPrice(Number(value)), color } })),
          { title: '涨跌额', value: { text: fmtChg(change), color } },
          { title: '涨跌幅', value: { text: fmtPct(prev && prev.close !== 0 && change != null ? change / prev.close * 100 : null), color } },
        ]
      },
    },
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
        show: false,
        upColor: UP_COLOR,
        downColor: DOWN_COLOR,
        noChangeColor: '#9aa3ad',
        text: { show: true, color: '#ffffff', size: 11 },
      },
    },
  },
  indicator: {
    tooltip: { showRule: TooltipShowRule.Always, showType: TooltipShowType.Standard, showName: false, showParams: false },
    ohlc: { upColor: UP_COLOR, downColor: DOWN_COLOR, noChangeColor: '#9aa3ad' },
  },
  xAxis: { tickText: { color: '#97a1ad' } },
  yAxis: { position: YAxisPosition.Left, tickText: { color: '#97a1ad' } },
  separator: { color: '#e8ebef' },
}

export type SubIndicator = 'VOL' | 'MACD' | 'KDJ' | 'RSI'

interface Props {
  /** 当前周期下要展示的 K 线（升序） */
  data: ChartBar[]
  dailyBars: ChartBar[]
  /** 主图均线周期，如 [5, 10, 20, 60]；空数组=不叠加 */
  mas?: number[]
  /** 副图指标；null=关闭副图 */
  sub?: SubIndicator | null
  extreme?: ExtremeResult | null
  onEventClick?: (event: ExtremeEvent) => void
  warningDropPercent?: number
  resetDropPercent?: number
  displayPrice: (day: string, price: number) => number
  priceLabel: string
  focusEvent?: { trade_date: string; reason: string } | null
}

export default function KLineChart({
  data,
  dailyBars,
  mas = [5, 10, 20],
  sub = 'VOL',
  extreme = null,
  onEventClick,
  warningDropPercent,
  resetDropPercent,
  displayPrice,
  priceLabel,
  focusEvent = null,
}: Props) {
  const hostRef = useRef<HTMLDivElement>(null)
  const [chart, setChart] = useState<Chart | null>(null)
  const [eventDetail, setEventDetail] = useState('')

  /* 初始化 */
  useEffect(() => {
    const el = hostRef.current
    if (!el) return
    const c = init(el, { locale: 'zh-CN' })
    if (!c) return
    c.setPriceVolumePrecision(0, c.getPriceVolumePrecision().volume)
    c.setStyles(LIGHT_STYLES)
    let lastPriceVisible = false
    let frame = 0
    const updateLastPriceMark = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const lastIndex = c.getDataList().length - 1
        const width = c.getSize('candle_pane', DomPosition.Main)?.width ?? 0
        const position = c.convertToPixel([{ dataIndex: lastIndex }], { paneId: 'candle_pane' })
        const x = Array.isArray(position) ? position[0]?.x : position.x
        const show = lastIndex >= 0 && x !== undefined && x >= 0 && x < width
        if (show === lastPriceVisible) return
        lastPriceVisible = show
        c.setStyles({ candle: { priceMark: { last: { show } } } })
      })
    }
    c.subscribeAction(ActionType.OnVisibleRangeChange, updateLastPriceMark)
    const ro = new ResizeObserver(() => {
      c.resize()
      updateLastPriceMark()
    })
    ro.observe(el)
    setChart(c)
    return () => {
      ro.disconnect()
      cancelAnimationFrame(frame)
      c.unsubscribeAction(ActionType.OnVisibleRangeChange, updateLastPriceMark)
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
    if (data.length > 0) {
      chart.setOffsetRightDistance(24)
      chart.scrollToRealTime(0)
    }
  }, [chart, data])

  useEffect(() => {
    if (!chart) return
    chart.removeOverlay({ groupId: 'extreme' })
    setEventDetail('')
    if (!extreme || !data.length) return
    const candlePane = chart.getDom('candle_pane', DomPosition.Main)
    const defaultCursor = candlePane?.style.cursor ?? ''
    const setMarkerCursor = (hovered: boolean) => {
      if (candlePane) candlePane.style.cursor = hovered ? 'pointer' : defaultCursor
      return false
    }
    const timestamp = (day: string) => {
      const value = eventTime(day)
      return data.find((bar) => bar.timestamp >= value)?.timestamp ?? data[data.length - 1].timestamp
    }
    const upperLanes = new Map<number, number>()
    const lowerLanes = new Map<number, number>()
    const boundaryTimestamps = new Set<number>()
    const drawEvent = (event: ExtremeEvent, text: string, label: string) => {
      const eventTimestamp = timestamp(event.trade_date)
      const bar = data.find((item) => item.timestamp === eventTimestamp)!
      const isHigh = event.record_type === 'high' || event.record_type === 'cycle_high'
      const triangle = event.record_type === 'high_start'
      const hollow = (event.record_type === 'high' && !event.is_cycle_maximum) || (event.record_type === 'low' && !event.is_cycle_minimum)
      const signal = TRADE_SIGNAL_MARKS[event.record_type]?.letter
      const above = isHigh || triangle || signal !== undefined
      const lanes = above ? upperLanes : lowerLanes
      const lane = lanes.get(eventTimestamp) ?? 0
      lanes.set(eventTimestamp, lane + 1)
      const pointPriceLabel = isHigh || event.record_type === 'low' ? fmtPrice(displayPrice(event.trade_date, event.price)) : undefined
      const color = event.record_type === 'high' ? UP_COLOR : event.record_type === 'low' ? DOWN_COLOR : EXTREME_EVENT_COLORS[event.record_type]
      chart.createOverlay({ name: 'extremePoint', groupId: 'extreme', lock: true,
        points: [{ timestamp: eventTimestamp, value: above ? bar.high : bar.low }],
        extendData: { color, lane, above, priceLabel: pointPriceLabel, signal, triangle, hollow },
        onMouseEnter: () => setMarkerCursor(true),
        onMouseLeave: () => setMarkerCursor(false),
        onClick: () => {
          setEventDetail(`${label} · ${text} · ${event.trade_date} · ${priceLabel} ${fmtPrice(displayPrice(event.trade_date, event.price))}`)
          onEventClick?.(event)
          return true
        },
      }, 'candle_pane')
    }
    for (const period of [...extreme.display_periods].reverse()) {
      const label = `${period.status === 'current' ? '当前' : ''}周期 ${period.number}`
      const boundaryTimestamp = timestamp(period.start_date)
      chart.createOverlay({
        name: 'extremePeriodLabel', groupId: 'extreme', lock: true,
        points: [
          { timestamp: boundaryTimestamp },
          { timestamp: timestamp(period.end_date ?? extreme.last_date ?? period.start_date) },
        ],
        extendData: { label },
      }, 'candle_pane')
      for (const boundary of [period.start_date, period.end_date]) {
        if (!boundary) continue
        const value = timestamp(boundary)
        if (!boundaryTimestamps.has(value)) {
          boundaryTimestamps.add(value)
          chart.createOverlay({
            name: 'extremePeriodBoundary', groupId: 'extreme', lock: true, zLevel: -10,
            points: [{ timestamp: value }],
          }, 'candle_pane')
        }
      }
      for (const [event, text] of [
        ...period.highs.map((event) => [event, event.is_cycle_maximum ? '周期最高' : '阶段高点'] as const),
        ...period.records.filter((event) => ['cycle_start', 'high_start', 'cycle_high', 'cycle_reset'].includes(event.record_type)).map((event) => [event, event.record_type === 'cycle_start' ? '周期起点' : event.record_type === 'high_start' ? '确认高点' : event.record_type === 'cycle_high' ? '最终高点' : '75%结束'] as const),
        ...period.lows.map((event) => [event, event.is_cycle_minimum ? '周期最低' : '阶段低点'] as const),
      ] as const) {
        drawEvent(event, text, label)
      }
    }
    for (const event of extreme.records) {
      const signal = TRADE_SIGNAL_MARKS[event.record_type]
      if (signal) drawEvent(event, signal.label, '交易信号')
    }
    return () => {
      setMarkerCursor(false)
      chart.removeOverlay({ groupId: 'extreme' })
    }
  }, [chart, data, extreme, onEventClick, displayPrice, priceLabel])

  useEffect(() => {
    if (!chart || !extreme || !data.length || warningDropPercent === undefined) return
    const changes: [number, Partial<ExtremeLevels>][] = []
    const ratio = warningDropPercent / 100
    const resetRatio = (resetDropPercent ?? 75) / 100
    for (const period of [...extreme.display_periods].reverse()) {
      const start = eventTime(period.start_date)
      const end = period.end_date ? eventTime(period.end_date) : Infinity
      const origin = period.cycle_start?.price
      if (origin === undefined) continue
      const activations = new Set(period.records.filter((event) => event.record_type === 'high_start')
        .map((event) => eventTime(event.trade_date)))
      let active = false
      let high = 0
      for (const bar of dailyBars) {
        if (bar.timestamp < start) continue
        if (bar.timestamp > end) break
        const previousHigh = high
        high = Math.max(high, bar.high)
        const activatedToday = activations.has(bar.timestamp)
        if (activatedToday) active = true
        if (active && (activatedToday || high > previousHigh)) {
          changes.push([bar.timestamp, {
            high,
            threshold: high - (high - origin) * ratio,
            resetThreshold: high - (high - origin) * resetRatio,
            resetPercent: resetRatio * 100,
          }])
        }
      }
      if (Number.isFinite(end)) changes.push([end + 1, {}])
    }
    if (!changes.length) return

    let next = 0
    let levels: Partial<ExtremeLevels> = {}
    const values = data.map(({ timestamp }) => {
      while (next < changes.length && changes[next][0] <= timestamp) {
        levels = changes[next][1]
        next++
      }
      return levels
    })
    chart.createIndicator({ name: EXTREME_LEVELS_INDICATOR, extendData: values }, true, { id: 'candle_pane' })
    return () => { chart.removeIndicator('candle_pane', EXTREME_LEVELS_INDICATOR) }
  }, [chart, data, dailyBars, extreme, warningDropPercent, resetDropPercent])

  useEffect(() => {
    if (!chart || !focusEvent || !data.length) return
    const [year, month, day] = focusEvent.trade_date.split('-').map(Number)
    const time = new Date(year, month - 1, day).getTime()
    const index = data.findIndex((bar) => bar.timestamp >= time)
    if (index < 0) return
    chart.setBarSpace(10)
    chart.scrollToDataIndex(Math.min(index + 20, data.length - 1), 0)
    chart.removeOverlay({ groupId: 'focusedEvent' })
    chart.createOverlay({ name: 'verticalStraightLine', groupId: 'focusedEvent', lock: true,
      points: [{ timestamp: data[index].timestamp }],
    }, 'candle_pane')
    setEventDetail(`${focusEvent.trade_date} · ${focusEvent.reason}`)
    return () => { chart.removeOverlay({ groupId: 'focusedEvent' }) }
  }, [chart, data, focusEvent])

  const masKey = mas.join(',')
  useEffect(() => {
    if (!chart) return
    const params = masKey ? masKey.split(',').map(Number) : []
    if (params.length > 0) {
      if (chart.getIndicatorByPaneId('candle_pane', 'MA')) {
        chart.overrideIndicator({ name: 'MA', calcParams: params, figures: params.map((period, index) => ({ key: `ma${index + 1}`, title: `M${period} `, type: 'line' })) }, 'candle_pane')
      } else {
        chart.createIndicator({ name: 'MA', calcParams: params, figures: params.map((period, index) => ({ key: `ma${index + 1}`, title: `M${period} `, type: 'line' })) }, true, { id: 'candle_pane' })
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
      chart.createIndicator(sub === 'VOL' ? { name: sub, calcParams: [], createTooltipDataSource: ({ crosshair, kLineDataList }) => ({ name: '', calcParamsText: '', icons: [], values: [{ title: '成交量 ', value: fmtHands(kLineDataList[crosshair.dataIndex ?? kLineDataList.length - 1]?.volume ?? 0) }] }) } : sub, false, {
        id: 'sub_pane',
        height: 90,
        minHeight: 0,
        dragEnabled: false,
      })
      // 保留与主图对齐的轴宽，但隐藏副图刻度、轴线及十字光标数值。
      const subAxis = chart.getDom('sub_pane', DomPosition.YAxis)
      if (subAxis) subAxis.style.visibility = 'hidden'
    } else {
      chart.removeIndicator('sub_pane')
    }
    chart.setStyles({ yAxis: { type: YAxisType.Normal } })
  }, [chart, sub])

  useEffect(() => {
    const host = hostRef.current
    if (!chart || !host || !sub) return
    const resize = () => {
      chart.resize()
      const mainHeight = chart.getSize('candle_pane')?.height ?? 0
      const subHeight = chart.getSize('sub_pane')?.height ?? 0
      chart.setPaneOptions({ id: 'sub_pane', height: Math.floor((mainHeight + subHeight) / 5), minHeight: 0, dragEnabled: false })
    }
    const observer = new ResizeObserver(resize)
    observer.observe(host)
    resize()
    return () => observer.disconnect()
  }, [chart, sub])

  return <div className="relative h-full w-full"><div ref={hostRef} className="h-full w-full" />{eventDetail && <button type="button" onClick={() => setEventDetail('')} className="absolute bottom-1 left-1 right-20 rounded border border-slate-200 bg-white/95 p-2 text-left text-xs leading-5 text-slate-600">{eventDetail}（点击关闭）</button>}</div>
}
