import { useState } from 'react'
import {
  AlertTriangle,
  Clock,
  Minus,
  Plus,
  ShieldAlert,
  ShoppingBag,
  Trash2,
} from 'lucide-react'
import type { Cart, Order, PreviewOrderResponse } from '../types'

interface CartPanelProps {
  cart: Cart | null
  preview: PreviewOrderResponse | null
  busy: boolean
  onUpdateQty: (dishId: string, qty: number) => Promise<void>
  onRemove: (dishId: string) => Promise<void>
  onClear: () => Promise<void>
  onPreview: (address?: string) => Promise<void>
  onPlace: (confirmationId: string, highValueConfirmed: boolean) => Promise<Order | null>
  onDiscardPreview: () => void
}

export function CartPanel({
  cart,
  preview,
  busy,
  onUpdateQty,
  onRemove,
  onClear,
  onPreview,
  onPlace,
  onDiscardPreview,
}: CartPanelProps) {
  const [address, setAddress] = useState('')
  const [hvAcknowledged, setHvAcknowledged] = useState(false)

  const hasItems = cart && cart.items.length > 0
  const needsHv = Boolean(preview?.requires_high_value_confirm)

  return (
    <div className="flex flex-col h-full bg-white border-l border-slate-200">
      <div className="px-4 py-3.5 border-b border-slate-200 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-orange-600" />
          <h2 className="font-semibold text-sm text-slate-900">Your Cart</h2>
          {hasItems && (
            <span className="text-[11px] font-semibold bg-orange-100 text-orange-700 px-2 py-0.5 rounded-full">
              {cart.item_count}
            </span>
          )}
        </div>
        {hasItems && (
          <button
            type="button"
            disabled={busy}
            onClick={onClear}
            className="text-xs text-slate-500 hover:text-red-600 transition"
          >
            Clear
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {!hasItems ? (
          <div className="h-full flex flex-col items-center justify-center text-center py-12 text-slate-400">
            <ShoppingBag className="h-10 w-10 mb-2 opacity-30" />
            <p className="text-sm font-medium text-slate-500">Your cart is empty</p>
            <p className="text-xs mt-1 max-w-[200px]">
              Ask Genie to search restaurants and add safe dishes for you.
            </p>
          </div>
        ) : (
          <>
            {cart.restaurant_name && (
              <div className="text-xs bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 flex items-center justify-between">
                <div>
                  <div className="font-semibold text-slate-800">{cart.restaurant_name}</div>
                  <div className="text-[11px] text-slate-500">{cart.restaurant_id}</div>
                </div>
                {cart.eta_minutes != null && (
                  <div className="flex items-center gap-1 text-emerald-700 font-medium">
                    <Clock className="h-3.5 w-3.5" />
                    <span>~{cart.eta_minutes} min</span>
                  </div>
                )}
              </div>
            )}

            {cart.warnings.map((w, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-800"
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>{w}</span>
              </div>
            ))}

            <div className="space-y-2.5">
              {cart.items.map((item) => (
                <div
                  key={item.dish_id}
                  className="rounded-xl border border-slate-200 p-3 flex flex-col gap-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`inline-block h-2.5 w-2.5 rounded-sm border shrink-0 ${
                            item.veg_type === 'veg'
                              ? 'border-emerald-600 bg-emerald-600'
                              : item.veg_type === 'egg'
                                ? 'border-amber-500 bg-amber-500'
                                : 'border-red-600 bg-red-600'
                          }`}
                        />
                        <span className="font-medium text-sm text-slate-900 truncate">
                          {item.dish_name}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        {item.dish_id} · ₹{item.unit_price} each
                        {item.jain_friendly ? ' · Jain' : ''}
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onRemove(item.dish_id)}
                      className="text-slate-400 hover:text-red-500 transition"
                      title="Remove item"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <div className="flex items-center justify-between">
                    <div className="inline-flex items-center border border-slate-200 rounded-lg overflow-hidden">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                        className="px-2 py-1 hover:bg-slate-100 text-slate-700"
                      >
                        <Minus className="h-3 w-3" />
                      </button>
                      <span className="px-2.5 text-xs font-semibold">{item.quantity}</span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                        className="px-2 py-1 hover:bg-slate-100 text-slate-700"
                      >
                        <Plus className="h-3 w-3" />
                      </button>
                    </div>
                    <span className="text-sm font-semibold text-slate-900">
                      ₹{item.line_total}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      {hasItems && (
        <div className="border-t border-slate-200 p-4 space-y-3 bg-slate-50/70">
          <div className="space-y-1 text-xs text-slate-600">
            <div className="flex justify-between">
              <span>Subtotal</span>
              <span>₹{cart.subtotal}</span>
            </div>
            <div className="flex justify-between">
              <span>Delivery fee</span>
              <span>{cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee}`}</span>
            </div>
            <div className="flex justify-between">
              <span>Taxes (5%)</span>
              <span>₹{cart.taxes}</span>
            </div>
            <div className="flex justify-between font-bold text-sm text-slate-900 pt-1.5 border-t border-slate-200">
              <span>Total</span>
              <span>₹{cart.total_amount}</span>
            </div>
          </div>

          {!preview ? (
            <>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder={cart.delivery_address || 'Delivery address (optional)'}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs focus:border-orange-500 focus:outline-none"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setHvAcknowledged(false)
                  onPreview(address.trim() || undefined)
                }}
                className="w-full rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-60 text-white font-semibold py-2.5 text-sm shadow-sm transition"
              >
                Preview Order
              </button>
            </>
          ) : (
            <div className="rounded-xl border border-orange-200 bg-orange-50 p-3 space-y-2.5">
              <div className="flex items-center justify-between text-xs font-semibold text-orange-900">
                <span>Order Preview Ready</span>
                <button
                  type="button"
                  onClick={onDiscardPreview}
                  className="text-orange-700 hover:underline font-normal"
                >
                  Cancel
                </button>
              </div>
              <div className="text-[11px] font-mono text-orange-800 break-all bg-white/70 rounded-lg px-2 py-1">
                ID: {preview.confirmation_id}
              </div>
              <div className="text-[11px] text-orange-800">
                Expires in 5 min · Bound to exact cart snapshot
              </div>

              {needsHv && (
                <label className="flex items-start gap-2 rounded-lg bg-red-50 border border-red-200 p-2 text-xs text-red-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={hvAcknowledged}
                    onChange={(e) => setHvAcknowledged(e.target.checked)}
                    className="mt-0.5 accent-red-600"
                  />
                  <span className="flex items-start gap-1">
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                    <span>
                      High-value order (&gt; ₹{preview.high_value_threshold_inr}). I confirm
                      placing this order for ₹{cart.total_amount}.
                    </span>
                  </span>
                </label>
              )}

              <button
                type="button"
                disabled={busy || !preview.confirmation_id || (needsHv && !hvAcknowledged)}
                onClick={async () => {
                  if (!preview.confirmation_id) return
                  await onPlace(preview.confirmation_id, hvAcknowledged)
                  setHvAcknowledged(false)
                }}
                className="w-full rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-semibold py-2.5 text-sm shadow-sm transition"
              >
                {needsHv ? 'Confirm High-Value Order' : `Confirm & Place Order (₹${cart.total_amount})`}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
