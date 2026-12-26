import { useCallback, useEffect, useRef, useState } from 'react'
import {
  LogOut,
  Package,
  RotateCcw,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  UtensilsCrossed,
  X,
} from 'lucide-react'
import * as api from './api'
import { AuthGate } from './components/AuthGate'
import { CartPanel } from './components/CartPanel'
import { OrdersPanel } from './components/OrdersPanel'
import { ToolCallCard } from './components/ToolCallCard'
import type { Cart, ChatMessage, Order, PreviewOrderResponse, ToolTrace, UserProfile } from './types'

const TOKEN_KEY = 'twiggy_genie_token'
const SESSION_KEY = 'twiggy_genie_session'

const STARTER_PROMPTS = [
  'Order something spicy under ₹300 that arrives in 30 minutes',
  'Show me top rated restaurants near me',
  'I want something nice',
  'Preview my cart and show the total',
]

function makeId() {
  return Math.random().toString(36).slice(2, 10)
}

export default function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY))
  const [user, setUser] = useState<UserProfile | null>(null)
  const [booting, setBooting] = useState<boolean>(Boolean(localStorage.getItem(TOKEN_KEY)))
  const [sessionId, setSessionId] = useState<string>(() => localStorage.getItem(SESSION_KEY) || `sess_${makeId()}`)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [cart, setCart] = useState<Cart | null>(null)
  const [cartBusy, setCartBusy] = useState(false)
  const [preview, setPreview] = useState<PreviewOrderResponse | null>(null)
  const [orders, setOrders] = useState<Order[]>([])
  const [showOrders, setShowOrders] = useState(false)
  const [showMobileCart, setShowMobileCart] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const bottomRef = useRef<HTMLDivElement | null>(null)

  const notify = (msg: string) => {
    setToast(msg)
    setTimeout(() => setToast((t) => (t === msg ? null : t)), 3500)
  }

  const refreshCart = useCallback(async (tok: string) => {
    try {
      const c = await api.fetchCart(tok)
      setCart(c)
    } catch {
      // ignore
    }
  }, [])

  const refreshOrders = useCallback(async (tok: string) => {
    try {
      const list = await api.fetchOrders(tok)
      setOrders(list)
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    const saved = localStorage.getItem(TOKEN_KEY)
    if (!saved) {
      setBooting(false)
      return
    }
    api
      .fetchProfile(saved)
      .then((profile) => {
        setToken(saved)
        setUser(profile)
        refreshCart(saved)
        refreshOrders(saved)
      })
      .catch(() => {
        localStorage.removeItem(TOKEN_KEY)
        setToken(null)
        setUser(null)
      })
      .finally(() => setBooting(false))
  }, [refreshCart, refreshOrders])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const handleAuthenticated = (newToken: string, profile: UserProfile) => {
    const newSess = `sess_${makeId()}`
    localStorage.setItem(TOKEN_KEY, newToken)
    localStorage.setItem(SESSION_KEY, newSess)
    setToken(newToken)
    setUser(profile)
    setSessionId(newSess)
    setMessages([])
    setPreview(null)
    refreshCart(newToken)
    refreshOrders(newToken)
  }

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(SESSION_KEY)
    setToken(null)
    setUser(null)
    setCart(null)
    setPreview(null)
    setMessages([])
    setOrders([])
  }

  const handleNewChat = async () => {
    if (!token) return
    await api.resetChatHistory(token, sessionId).catch(() => {})
    const newSess = `sess_${makeId()}`
    localStorage.setItem(SESSION_KEY, newSess)
    setSessionId(newSess)
    setMessages([])
    notify('Started a fresh conversation.')
  }

  const sendMessage = async (textToSend?: string) => {
    const text = (textToSend ?? input).trim()
    if (!text || !token || sending) return
    setInput('')
    setSending(true)

    const userMsg: ChatMessage = { id: makeId(), role: 'user', content: text }
    const assistantId = makeId()
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      toolCalls: [],
    }
    setMessages((prev) => [...prev, userMsg, assistantMsg])

    try {
      await api.streamChat(token, text, sessionId, {
        onToken: (chunk) => {
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + chunk } : m)),
          )
        },
        onToolCall: (tc: ToolTrace) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, toolCalls: [...(m.toolCalls || []), tc] } : m,
            ),
          )
        },
        onToolResult: (name, result) => {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== assistantId) return m
              const list = [...(m.toolCalls || [])]
              for (let i = list.length - 1; i >= 0; i--) {
                if (list[i].name === name && !list[i].result) {
                  list[i] = { ...list[i], result }
                  break
                }
              }
              return { ...m, toolCalls: list }
            }),
          )
          if (name === 'place_order' && result.success) {
            setPreview(null)
            refreshOrders(token)
            notify(`Order ${(result.order as Order | undefined)?.order_id || ''} placed!`)
          }
        },
        onCartUpdate: (updatedCart) => {
          setCart(updatedCart)
        },
        onConfirmationRequired: (payload) => {
          setPreview({
            success: true,
            confirmation_id: payload.confirmation_id,
            expires_at: payload.expires_at,
            requires_high_value_confirm: payload.requires_high_value_confirm,
            high_value_confirmed: false,
            high_value_threshold_inr: payload.high_value_threshold_inr,
            exceeds_user_budget: false,
            cart: payload.cart,
            violations: [],
            message: 'Review and confirm your order.',
          })
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, confirmation: payload } : m)),
          )
        },
        onDone: (finalText) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId && !m.content ? { ...m, content: finalText } : m,
            ),
          )
        },
        onError: (msg) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: msg } : m,
            ),
          )
        },
      })
      refreshCart(token)
    } finally {
      setSending(false)
    }
  }

  const handleUpdateQty = async (dishId: string, qty: number) => {
    if (!token) return
    setCartBusy(true)
    try {
      const res = await api.updateCartItemQty(token, dishId, qty)
      if (res.cart) setCart(res.cart)
      setPreview(null)
      if (!res.success) notify(res.message)
    } finally {
      setCartBusy(false)
    }
  }

  const handleRemoveItem = async (dishId: string) => {
    if (!token) return
    setCartBusy(true)
    try {
      const res = await api.removeCartItem(token, dishId)
      if (res.cart) setCart(res.cart)
      setPreview(null)
    } finally {
      setCartBusy(false)
    }
  }

  const handleClearCart = async () => {
    if (!token) return
    setCartBusy(true)
    try {
      const c = await api.clearCart(token)
      setCart(c)
      setPreview(null)
    } finally {
      setCartBusy(false)
    }
  }

  const handlePreviewOrder = async (address?: string) => {
    if (!token) return
    setCartBusy(true)
    try {
      const res = await api.previewOrder(token, address)
      if (res.cart) setCart(res.cart)
      if (res.success) {
        setPreview(res)
        notify('Order preview created (expires in 5 min).')
      } else {
        notify(res.message)
      }
    } finally {
      setCartBusy(false)
    }
  }

  const handlePlaceOrder = async (confirmationId: string, highValueConfirmed: boolean) => {
    if (!token) return null
    setCartBusy(true)
    try {
      const res = await api.placeOrder(token, confirmationId, highValueConfirmed)
      if (res.success && res.order) {
        setPreview(null)
        await refreshCart(token)
        await refreshOrders(token)
        setShowOrders(true)
        notify(`Order ${res.order.order_id} placed!`)
        return res.order
      }
      notify(res.message)
      return null
    } finally {
      setCartBusy(false)
    }
  }

  const handleCancelOrder = async (orderId: string) => {
    if (!token) return
    const res = await api.cancelOrder(token, orderId)
    notify(res.message)
    await refreshOrders(token)
  }

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-500 text-sm">
        Loading Twiggy Genie...
      </div>
    )
  }

  if (!token || !user) {
    return <AuthGate onAuthenticated={handleAuthenticated} />
  }

  return (
    <div className="h-screen flex flex-col bg-slate-50 overflow-hidden">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-4 py-3 flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-9 w-9 rounded-xl bg-orange-600 text-white flex items-center justify-center shrink-0">
            <UtensilsCrossed className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="font-bold text-sm text-slate-900 leading-none">Twiggy Genie</div>
            <div className="text-[11px] text-slate-500 mt-0.5 flex items-center gap-1.5 truncate">
              <ShieldCheck className="h-3 w-3 text-emerald-600 shrink-0" />
              <span className="uppercase font-semibold text-emerald-700">{user.diet}</span>
              <span>· {user.city}</span>
              {user.allergens.length > 0 && (
                <span className="text-red-600 truncate">
                  · No {user.allergens.join(', ')}
                </span>
              )}
              {user.budget && <span>· ≤ ₹{user.budget}</span>}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={handleNewChat}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-600 hover:bg-slate-100"
            title="New conversation"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">New Chat</span>
          </button>
          <button
            type="button"
            onClick={() => {
              refreshOrders(token)
              setShowOrders(true)
            }}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            <Package className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Orders ({orders.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setShowMobileCart(true)}
            className="lg:hidden inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-orange-50 text-orange-700"
          >
            <ShoppingBag className="h-3.5 w-3.5" />
            <span>{cart?.item_count || 0}</span>
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-red-600"
            title="Sign out"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex-1 flex min-h-0">
        {/* Chat Column */}
        <main className="flex-1 flex flex-col min-w-0">
          <div className="flex-1 overflow-y-auto px-4 py-6">
            <div className="max-w-3xl mx-auto space-y-5">
              {messages.length === 0 && (
                <div className="text-center py-12 space-y-5">
                  <div className="inline-flex h-14 w-14 rounded-2xl bg-orange-100 text-orange-600 items-center justify-center">
                    <Sparkles className="h-7 w-7" />
                  </div>
                  <div>
                    <h2 className="text-xl font-bold text-slate-900">
                      What are you craving, {user.display_name}?
                    </h2>
                    <p className="text-sm text-slate-500 mt-1">
                      Every search, menu, and cart item enforces your diet & allergen guardrails automatically.
                    </p>
                  </div>
                  <div className="flex flex-wrap justify-center gap-2 max-w-xl mx-auto">
                    {STARTER_PROMPTS.map((p) => (
                      <button
                        key={p}
                        type="button"
                        onClick={() => sendMessage(p)}
                        className="px-3.5 py-2 rounded-full bg-white border border-slate-200 hover:border-orange-300 hover:text-orange-700 text-xs font-medium text-slate-700 shadow-sm transition"
                      >
                        {p}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[85%] space-y-2 ${
                      m.role === 'user' ? 'items-end' : 'items-start'
                    }`}
                  >
                    {m.toolCalls && m.toolCalls.length > 0 && (
                      <div className="space-y-1.5">
                        {m.toolCalls.map((tc, i) => (
                          <ToolCallCard key={`${m.id}-tc-${i}`} tool={tc} />
                        ))}
                      </div>
                    )}

                    {(m.content || (sending && m.role === 'assistant')) && (
                      <div
                        className={`rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap shadow-sm ${
                          m.role === 'user'
                            ? 'bg-orange-600 text-white rounded-br-md'
                            : 'bg-white border border-slate-200 text-slate-800 rounded-bl-md'
                        }`}
                      >
                        {m.content || (
                          <span className="text-slate-400 animate-pulse">Thinking...</span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              <div ref={bottomRef} />
            </div>
          </div>

          {/* Input Bar */}
          <div className="border-t border-slate-200 bg-white px-4 py-3 shrink-0">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                sendMessage()
              }}
              className="max-w-3xl mx-auto flex items-center gap-2"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask Genie: e.g. 'Spicy veg dish under ₹300 in 30 mins' or 'Make it two'"
                className="flex-1 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white px-4 py-2.5 text-sm focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-100"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="h-10 px-4 rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white font-semibold text-sm inline-flex items-center gap-1.5 transition shrink-0"
              >
                <Send className="h-4 w-4" />
                <span className="hidden sm:inline">Send</span>
              </button>
            </form>
          </div>
        </main>

        {/* Desktop Live Cart Panel */}
        <aside className="hidden lg:block w-80 xl:w-96 shrink-0">
          <CartPanel
            cart={cart}
            preview={preview}
            busy={cartBusy}
            onUpdateQty={handleUpdateQty}
            onRemove={handleRemoveItem}
            onClear={handleClearCart}
            onPreview={handlePreviewOrder}
            onPlace={handlePlaceOrder}
            onDiscardPreview={() => setPreview(null)}
          />
        </aside>
      </div>

      {/* Mobile Cart Drawer */}
      {showMobileCart && (
        <div className="lg:hidden fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
          <div className="w-full max-w-sm h-full bg-white flex flex-col">
            <div className="p-2 flex justify-end border-b border-slate-100">
              <button
                type="button"
                onClick={() => setShowMobileCart(false)}
                className="p-1.5 rounded-lg hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 min-h-0">
              <CartPanel
                cart={cart}
                preview={preview}
                busy={cartBusy}
                onUpdateQty={handleUpdateQty}
                onRemove={handleRemoveItem}
                onClear={handleClearCart}
                onPreview={handlePreviewOrder}
                onPlace={handlePlaceOrder}
                onDiscardPreview={() => setPreview(null)}
              />
            </div>
          </div>
        </div>
      )}

      {/* Orders Drawer */}
      {showOrders && (
        <OrdersPanel
          orders={orders}
          onClose={() => setShowOrders(false)}
          onRefresh={() => refreshOrders(token)}
          onCancelOrder={handleCancelOrder}
        />
      )}

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-20 left-1/2 -translate-x-1/2 z-50 bg-slate-900 text-white text-xs font-medium px-4 py-2.5 rounded-full shadow-lg">
          {toast}
        </div>
      )}
    </div>
  )
}
