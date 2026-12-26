import { useState } from 'react'
import { ShieldCheck, Sparkles, UtensilsCrossed } from 'lucide-react'
import * as api from '../api'
import type { DietType, UserProfile } from '../types'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Chennai', 'Mangalore']
const ALLERGEN_OPTIONS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

interface AuthGateProps {
  onAuthenticated: (token: string, user: UserProfile) => void
}

export function AuthGate({ onAuthenticated }: AuthGateProps) {
  const [mode, setMode] = useState<'demo' | 'login' | 'signup'>('demo')
  const [displayName, setDisplayName] = useState('Guest Foodie')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [diet, setDiet] = useState<DietType>('veg')
  const [allergens, setAllergens] = useState<string[]>(['peanut'])
  const [city, setCity] = useState('Bengaluru')
  const [budget, setBudget] = useState('500')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError(null)
    try {
      const parsedBudget = budget.trim() ? Number(budget) : null
      if (mode === 'demo') {
        const res = await api.startDemoSession({
          display_name: displayName || 'Demo Guest',
          diet,
          allergens,
          city,
          budget: parsedBudget && parsedBudget > 0 ? parsedBudget : null,
        })
        onAuthenticated(res.token, res.user)
      } else if (mode === 'signup') {
        const res = await api.signup({
          email,
          password,
          display_name: displayName || email.split('@')[0],
          diet,
          allergens,
          city,
          budget: parsedBudget && parsedBudget > 0 ? parsedBudget : null,
        })
        onAuthenticated(res.token, res.user)
      } else {
        const res = await api.login({ email, password })
        onAuthenticated(res.token, res.user)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-orange-50 via-white to-amber-50 flex items-center justify-center p-4">
      <div className="w-full max-w-4xl bg-white rounded-3xl shadow-xl border border-orange-100 overflow-hidden grid md:grid-cols-5">
        <div className="md:col-span-2 bg-gradient-to-br from-orange-600 to-amber-500 text-white p-8 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2.5 mb-6">
              <div className="h-10 w-10 rounded-xl bg-white/20 flex items-center justify-center">
                <UtensilsCrossed className="h-5 w-5" />
              </div>
              <span className="text-xl font-bold tracking-tight">Twiggy Genie</span>
            </div>
            <h1 className="text-2xl font-bold leading-snug mb-3">
              Order safely with natural language.
            </h1>
            <p className="text-orange-50 text-sm leading-relaxed">
              Powered by real restaurant menus (120 restaurants, 3,000 dishes),
              Gemini tool calling, and the official Model Context Protocol (MCP).
            </p>
          </div>
          <div className="space-y-3 mt-8 text-xs text-orange-50">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Hard backend diet & allergen blocking</span>
            </div>
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 shrink-0" />
              <span>Single-use preview confirmation IDs</span>
            </div>
          </div>
        </div>

        <div className="md:col-span-3 p-8">
          <div className="flex gap-1 bg-slate-100 p-1 rounded-xl mb-6 text-sm font-medium">
            {(['demo', 'login', 'signup'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setMode(t)
                  setError(null)
                }}
                className={`flex-1 py-2 rounded-lg transition ${
                  mode === t ? 'bg-white text-orange-600 shadow-sm' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {t === 'demo' ? 'Start Demo Session' : t === 'login' ? 'Log In' : 'Sign Up'}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode !== 'demo' && (
              <>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Email</label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Password</label>
                  <input
                    type="password"
                    required
                    minLength={mode === 'signup' ? 6 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none focus:ring-2 focus:ring-orange-100"
                  />
                </div>
              </>
            )}

            {mode !== 'login' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Name</label>
                    <input
                      type="text"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-orange-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">City</label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-orange-500 focus:outline-none"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Dietary Preference</label>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as DietType)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-orange-500 focus:outline-none"
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="eggetarian">Eggetarian</option>
                      <option value="nonveg">Non-Vegetarian</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">Max Budget (₹, optional)</label>
                    <input
                      type="number"
                      min={50}
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      placeholder="500"
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-orange-500 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                    Blocked Allergens (strictly enforced by backend)
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {ALLERGEN_OPTIONS.map((a) => {
                      const active = allergens.includes(a)
                      return (
                        <button
                          key={a}
                          type="button"
                          onClick={() => toggleAllergen(a)}
                          className={`px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                            active
                              ? 'bg-red-50 border-red-300 text-red-700'
                              : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300'
                          }`}
                        >
                          {active ? `No ${a.replace('_', ' ')}` : a.replace('_', ' ')}
                        </button>
                      )
                    })}
                  </div>
                </div>
              </>
            )}

            {error && (
              <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-xs text-red-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-xl bg-orange-600 hover:bg-orange-700 disabled:opacity-60 text-white font-semibold py-2.5 text-sm shadow-sm transition"
            >
              {loading
                ? 'Connecting...'
                : mode === 'demo'
                  ? 'Start Ordering with Genie'
                  : mode === 'login'
                    ? 'Log In'
                    : 'Create Account'}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
