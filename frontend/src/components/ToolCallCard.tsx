import { useState } from 'react'
import { ChevronDown, ChevronRight, Wrench, CheckCircle2, XCircle } from 'lucide-react'
import type { ToolTrace } from '../types'

export function ToolCallCard({ tool }: { tool: ToolTrace }) {
  const [open, setOpen] = useState(false)
  const failed = tool.result && tool.result.success === false

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 overflow-hidden text-xs">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-3 py-2 hover:bg-slate-100 transition text-left"
      >
        <div className="flex items-center gap-2 min-w-0">
          {open ? (
            <ChevronDown className="h-3.5 w-3.5 text-slate-400 shrink-0" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-slate-400 shrink-0" />
          )}
          <Wrench className="h-3.5 w-3.5 text-orange-500 shrink-0" />
          <span className="font-mono font-semibold text-slate-700 truncate">{tool.name}</span>
          <span className="text-slate-400 truncate hidden sm:inline">
            {JSON.stringify(tool.args)}
          </span>
        </div>
        {tool.result ? (
          failed ? (
            <XCircle className="h-3.5 w-3.5 text-red-500 shrink-0" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
          )
        ) : (
          <span className="text-[10px] text-orange-500 font-medium animate-pulse shrink-0">running</span>
        )}
      </button>
      {open && (
        <div className="border-t border-slate-200 p-3 space-y-2 bg-white">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
              Arguments
            </div>
            <pre className="text-[11px] bg-slate-50 p-2 rounded-lg overflow-x-auto text-slate-700">
              {JSON.stringify(tool.args, null, 2)}
            </pre>
          </div>
          {tool.result && (
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                Result
              </div>
              <pre className="text-[11px] bg-slate-50 p-2 rounded-lg overflow-x-auto max-h-56 text-slate-700">
                {JSON.stringify(tool.result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
