import type {
  Cart,
  DietType,
  Order,
  PreviewOrderResponse,
  ToolTrace,
  UserProfile,
} from './types'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || ''

function authHeaders(token: string | null): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers['Authorization'] = `Bearer ${token}`
  return headers
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `HTTP ${res.status}`
    try {
      const data = await res.json()
      msg = data.detail || data.message || msg
    } catch {
      // ignore parse error
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export async function startDemoSession(payload: {
  display_name: string
  diet: DietType
  allergens: string[]
  city: string
  budget?: number | null
}): Promise<{ token: string; user: UserProfile }> {
  const res = await fetch(`${API_BASE}/api/auth/demo`, {
    method: 'POST',
    headers: authHeaders(null),
    body: JSON.stringify(payload),
  })
  return handleJson(res)
}

export async function signup(payload: {
  email: string
  password: string
  display_name: string
  diet: DietType
  allergens: string[]
  city: string
  budget?: number | null
}): Promise<{ token: string; user: UserProfile }> {
  const res = await fetch(`${API_BASE}/api/auth/signup`, {
    method: 'POST',
    headers: authHeaders(null),
    body: JSON.stringify(payload),
  })
  return handleJson(res)
}

export async function login(payload: {
  email: string
  password: string
}): Promise<{ token: string; user: UserProfile }> {
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: authHeaders(null),
    body: JSON.stringify(payload),
  })
  return handleJson(res)
}

export async function fetchProfile(token: string): Promise<UserProfile> {
  const res = await fetch(`${API_BASE}/api/profile`, { headers: authHeaders(token) })
  return handleJson(res)
}

export async function updateProfile(
  token: string,
  payload: Partial<Pick<UserProfile, 'display_name' | 'diet' | 'allergens' | 'city' | 'budget' | 'default_address'>>,
): Promise<UserProfile> {
  const res = await fetch(`${API_BASE}/api/profile`, {
    method: 'PATCH',
    headers: authHeaders(token),
    body: JSON.stringify(payload),
  })
  return handleJson(res)
}

export async function fetchCart(token: string): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart`, { headers: authHeaders(token) })
  return handleJson(res)
}

export async function updateCartItemQty(token: string, dishId: string, quantity: number) {
  const res = await fetch(`${API_BASE}/api/cart/items/${encodeURIComponent(dishId)}?quantity=${quantity}`, {
    method: 'PATCH',
    headers: authHeaders(token),
  })
  return handleJson<{ success: boolean; message: string; cart?: Cart }>(res)
}

export async function removeCartItem(token: string, dishId: string) {
  const res = await fetch(`${API_BASE}/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
  return handleJson<{ success: boolean; message: string; cart?: Cart }>(res)
}

export async function clearCart(token: string): Promise<Cart> {
  const res = await fetch(`${API_BASE}/api/cart`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
  return handleJson(res)
}

export async function previewOrder(
  token: string,
  deliveryAddress?: string,
  highValueConfirmed = false,
): Promise<PreviewOrderResponse> {
  const res = await fetch(`${API_BASE}/api/orders/preview`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({
      delivery_address: deliveryAddress || null,
      high_value_confirmed: highValueConfirmed,
    }),
  })
  return handleJson(res)
}

export async function placeOrder(
  token: string,
  confirmationId: string,
  highValueConfirmed = false,
): Promise<{ success: boolean; message: string; requires_high_value_confirm?: boolean; order?: Order }> {
  const res = await fetch(`${API_BASE}/api/orders/place`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({
      confirmation_id: confirmationId,
      high_value_confirmed: highValueConfirmed,
    }),
  })
  return handleJson(res)
}

export async function fetchOrders(token: string): Promise<Order[]> {
  const res = await fetch(`${API_BASE}/api/orders`, { headers: authHeaders(token) })
  return handleJson(res)
}

export async function trackOrder(token: string, orderId: string) {
  const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}`, {
    headers: authHeaders(token),
  })
  return handleJson<{ success: boolean; message: string; order?: Order }>(res)
}

export async function cancelOrder(token: string, orderId: string) {
  const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: 'POST',
    headers: authHeaders(token),
  })
  return handleJson<{ success: boolean; message: string; order?: Order }>(res)
}

export async function resetChatHistory(token: string, sessionId: string) {
  await fetch(`${API_BASE}/api/chat/history?session_id=${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
}

export interface StreamHandlers {
  onToken: (text: string) => void
  onToolCall: (tc: ToolTrace) => void
  onToolResult: (name: string, result: Record<string, unknown>) => void
  onCartUpdate: (cart: Cart) => void
  onConfirmationRequired: (payload: {
    confirmation_id: string
    expires_at?: string
    requires_high_value_confirm: boolean
    high_value_threshold_inr: number
    cart?: Cart
  }) => void
  onDone: (text: string) => void
  onError: (msg: string) => void
}

export async function streamChat(
  token: string,
  message: string,
  sessionId: string,
  handlers: StreamHandlers,
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ message, session_id: sessionId }),
  })

  if (!res.ok || !res.body) {
    handlers.onError(`Chat request failed (HTTP ${res.status}).`)
    return
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() || ''

    for (const block of chunks) {
      let event = 'message'
      const dataLines: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
      }
      if (dataLines.length === 0) continue
      try {
        const data = JSON.parse(dataLines.join('\n'))
        if (event === 'token') handlers.onToken(data.text || '')
        else if (event === 'tool_call') handlers.onToolCall({ name: data.name, args: data.args || {} })
        else if (event === 'tool_result') handlers.onToolResult(data.name, data.result || {})
        else if (event === 'cart_update' && data.cart) handlers.onCartUpdate(data.cart as Cart)
        else if (event === 'confirmation_required') handlers.onConfirmationRequired(data)
        else if (event === 'done') handlers.onDone(data.text || '')
        else if (event === 'error') handlers.onError(data.message || 'Unknown error')
      } catch {
        // skip malformed SSE line
      }
    }
  }
}
