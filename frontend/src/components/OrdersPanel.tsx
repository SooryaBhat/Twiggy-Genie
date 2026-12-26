import { Clock, RefreshCw, X, Ban } from 'lucide-react'
import type { Order } from '../types'

interface OrdersPanelProps {
  orders: Order[]
  onClose: () => void
  onRefresh: () => void
  onCancelOrder: (orderId: string) => Promise<void>
}

const STATUS_STYLE: Record<Order['status'], string> = {
  confirmed: 'bg-blue-50 text-blue-700 border-blue-200',
  preparing: 'bg-amber-50 text-amber-700 border-amber-200',
  out_for_delivery: 'bg-purple-50 text-purple-700 border-purple-200',
  delivered: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  cancelled: 'bg-slate-100 text-slate-500 border-slate-200',
}

export function OrdersPanel({ orders, onClose, onRefresh, onCancelOrder }: OrdersPanelProps) {
  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
      <div className="w-full max-w-md bg-white h-full shadow-2xl flex flex-col">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <h2 className="font-bold text-base text-slate-900">Your Orders</h2>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-600"
              title="Refresh statuses"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-600"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {orders.length === 0 ? (
            <div className="text-center py-16 text-sm text-slate-400">
              No orders placed yet.
            </div>
          ) : (
            orders.map((o) => (
              <div key={o.order_id} className="rounded-2xl border border-slate-200 p-4 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-mono font-bold text-xs text-slate-800">{o.order_id}</div>
                    <div className="text-sm font-semibold text-slate-900 mt-0.5">
                      {o.restaurant_name || o.restaurant_id}
                    </div>
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border capitalize ${STATUS_STYLE[o.status]}`}
                  >
                    {o.status.replace(/_/g, ' ')}
                  </span>
                </div>

                <div className="text-xs text-slate-600 space-y-0.5">
                  {o.items.map((item) => (
                    <div key={`${o.order_id}-${item.dish_id}`} className="flex justify-between">
                      <span>{item.quantity}x {item.dish_name}</span>
                      <span>₹{item.line_total}</span>
                    </div>
                  ))}
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
                  <div className="font-bold text-slate-900">Total ₹{o.total_amount}</div>
                  {o.remaining_minutes != null && o.status !== 'cancelled' && o.status !== 'delivered' && (
                    <div className="flex items-center gap-1 text-emerald-700 font-medium">
                      <Clock className="h-3.5 w-3.5" />
                      <span>~{o.remaining_minutes} min left</span>
                    </div>
                  )}
                </div>

                {(o.status === 'confirmed' || o.status === 'preparing') && (
                  <button
                    type="button"
                    onClick={() => onCancelOrder(o.order_id)}
                    className="inline-flex items-center gap-1.5 text-xs text-red-600 hover:text-red-700 font-medium"
                  >
                    <Ban className="h-3.5 w-3.5" />
                    Cancel Order
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
