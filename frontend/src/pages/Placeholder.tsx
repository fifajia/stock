import { Wrench } from 'lucide-react'
import { Card } from '@/components/ui/primitives'
import type { NavItem } from '@/nav'

/** 模块建设中占位页：展示模块规划与依赖的后端接口 */
export default function Placeholder({ nav }: { nav: NavItem }) {
  const Icon = nav.icon
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex items-center gap-4 py-6">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-100 text-slate-400">
            <Icon className="h-7 w-7" />
          </div>
          <div>
            <div className="flex items-center gap-2 text-base font-semibold text-slate-800">
              {nav.label}
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-600 ring-1 ring-inset ring-amber-600/20">
                <Wrench className="h-3 w-3" /> 建设中
              </span>
            </div>
            <div className="mt-0.5 text-sm text-slate-400">{nav.desc}</div>
          </div>
        </div>
      </Card>

      {nav.plan && nav.plan.length > 0 && (
        <Card title="功能规划">
          <ul className="space-y-2">
            {nav.plan.map((p) => (
              <li key={p} className="flex items-start gap-2 text-sm text-slate-600">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                {p}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {nav.api && nav.api.length > 0 && (
        <Card title="依赖的后端接口（待实现）">
          <div className="flex flex-wrap gap-2">
            {nav.api.map((a) => (
              <code
                key={a}
                className="rounded-md bg-slate-100 px-2 py-1 font-mono text-xs text-slate-600"
              >
                {a}
              </code>
            ))}
          </div>
        </Card>
      )}

      <p className="px-1 text-xs text-slate-400">
        该模块的前端页面与后端接口将在对应开发阶段实现，届时此占位页将被替换。
      </p>
    </div>
  )
}
