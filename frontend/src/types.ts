export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export interface UserProfile {
  id: string
  email?: string | null
  display_name: string
  diet: DietType
  allergens: string[]
  city: string
  budget?: number | null
  default_address?: string | null
  account_type: string
}

export interface CartItem {
  dish_id: string
  restaurant_id: string
  restaurant_name: string
  dish_name: string
  veg_type: string
  jain_friendly: boolean
  allergens: string[]
  spice_level: number
  quantity: number
  unit_price: number
  line_total: number
  prep_minutes: number
}

export interface Cart {
  cart_id: string
  cart_version: number
  restaurant_id?: string | null
  restaurant_name?: string | null
  restaurant_is_open?: boolean | null
  delivery_address?: string | null
  items: CartItem[]
  item_count: number
  subtotal: number
  delivery_fee: number
  taxes: number
  total_amount: number
  eta_minutes?: number | null
  requires_high_value_confirm: boolean
  warnings: string[]
}

export interface PreviewOrderResponse {
  success: boolean
  confirmation_id?: string | null
  expires_at?: string | null
  expires_in_seconds?: number | null
  requires_high_value_confirm: boolean
  high_value_confirmed: boolean
  high_value_threshold_inr: number
  exceeds_user_budget: boolean
  user_budget?: number | null
  cart?: Cart | null
  violations: Array<{ code: string; message: string }>
  message: string
}

export interface OrderItem {
  dish_id: string
  restaurant_id: string
  dish_name: string
  quantity: number
  unit_price: number
  line_total: number
}

export interface Order {
  order_id: string
  restaurant_id?: string | null
  restaurant_name?: string | null
  status: 'confirmed' | 'preparing' | 'out_for_delivery' | 'delivered' | 'cancelled'
  subtotal: number
  delivery_fee: number
  taxes: number
  total_amount: number
  eta_minutes: number
  remaining_minutes?: number | null
  delivery_address?: string | null
  placed_at: string
  cancelled_at?: string | null
  items: OrderItem[]
}

export interface ToolTrace {
  name: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  toolCalls?: ToolTrace[]
  confirmation?: {
    confirmation_id: string
    expires_at?: string
    requires_high_value_confirm: boolean
    high_value_threshold_inr: number
    cart?: Cart
  }
}
