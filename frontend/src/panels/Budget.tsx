import { useCallback, useEffect, useState } from 'react'
import { useStudio } from '../studio'
import * as api from '../api'
import type { ProductionBudget, BudgetCategory, BudgetItem, ProductionExpense, AIBudgetResult } from '../types'

/* ------------------------------------------------------------------ helpers */

const fmt = (n: number, currency = 'INR') => {
  try { return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 0 }).format(n) }
  catch { return `${currency} ${n.toLocaleString()}` }
}

const pct = (a: number, b: number) => b > 0 ? Math.min(Math.round((a / b) * 100), 100) : 0

/* ------------------------------------------------------------------ sub-components */

function ProgressBar({ value, max, color = '#d4a84b' }: { value: number; max: number; color?: string }) {
  const p = pct(value, max)
  return (
    <div className="h-1.5 rounded-full overflow-hidden" style={{ backgroundColor: 'rgba(255,255,255,0.06)' }}>
      <div className="h-full rounded-full transition-all" style={{ width: `${p}%`, backgroundColor: p > 90 ? '#ef4444' : color }} />
    </div>
  )
}

function ItemRow({ item, currency, onRemove }: { item: BudgetItem; currency: string; onRemove: () => void }) {
  return (
    <div className="flex items-center gap-3 px-3 py-2 rounded-lg hover:bg-zinc-800/30 group text-xs">
      <span className="flex-1 text-zinc-300">{item.name}</span>
      <span className="text-zinc-500 w-16 text-right">{item.quantity} × {fmt(item.rate, currency)}</span>
      <span className="text-zinc-400 w-24 text-right font-medium">{fmt(item.estimated, currency)}</span>
      <span className={`w-24 text-right font-medium ${item.actual > item.estimated ? 'text-red-400' : 'text-emerald-400'}`}>{fmt(item.actual, currency)}</span>
      <button onClick={onRemove} className="text-zinc-600 hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity text-sm" title="Remove">×</button>
    </div>
  )
}

function CategorySection({ cat, currency, projectId, onRefresh }: { cat: BudgetCategory; currency: string; projectId: string; onRefresh: () => void }) {
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [qty, setQty] = useState('1')
  const [rate, setRate] = useState('0')

  const totalEst = cat.items.reduce((s, i) => s + i.estimated, 0)
  const totalAct = cat.items.reduce((s, i) => s + i.actual, 0)

  const handleAdd = async () => {
    if (!name.trim()) return
    await api.addBudgetItem(projectId, cat.id, { name: name.trim(), quantity: parseFloat(qty) || 1, rate: parseFloat(rate) || 0 })
    setName(''); setQty('1'); setRate('0'); setAdding(false)
    onRefresh()
  }

  return (
    <div className="rounded-xl border p-4" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: 'rgba(255,255,255,0.02)' }}>
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold text-zinc-200">{cat.name}</h3>
        <div className="flex items-center gap-4 text-xs">
          <span className="text-zinc-500">Estimated: <span className="text-zinc-300">{fmt(totalEst, currency)}</span></span>
          <span className="text-zinc-500">Actual: <span className={totalAct > totalEst ? 'text-red-400' : 'text-emerald-400'}>{fmt(totalAct, currency)}</span></span>
        </div>
      </div>

      {cat.allocated > 0 && <ProgressBar value={totalAct} max={cat.allocated} />}

      {/* Items header */}
      {cat.items.length > 0 && (
        <div className="flex items-center gap-3 px-3 py-1 mt-2 text-[10px] uppercase tracking-wider text-zinc-600">
          <span className="flex-1">Item</span>
          <span className="w-16 text-right">Qty × Rate</span>
          <span className="w-24 text-right">Estimated</span>
          <span className="w-24 text-right">Actual</span>
          <span className="w-4" />
        </div>
      )}

      {cat.items.map(item => (
        <ItemRow key={item.id} item={item} currency={currency} onRemove={async () => { await api.removeBudgetItem(projectId, item.id); onRefresh() }} />
      ))}

      {adding ? (
        <div className="flex items-center gap-2 mt-2 px-3">
          <input value={name} onChange={e => setName(e.target.value)} placeholder="Item name" className="flex-1 bg-zinc-800/50 border border-zinc-700 rounded px-2 py-1.5 text-xs text-zinc-200 placeholder:text-zinc-600 outline-none focus:border-zinc-500" autoFocus />
          <input value={qty} onChange={e => setQty(e.target.value)} placeholder="Qty" className="w-14 bg-zinc-800/50 border border-zinc-700 rounded px-2 py-1.5 text-xs text-zinc-200 text-center outline-none focus:border-zinc-500" />
          <input value={rate} onChange={e => setRate(e.target.value)} placeholder="Rate" className="w-20 bg-zinc-800/50 border border-zinc-700 rounded px-2 py-1.5 text-xs text-zinc-200 text-right outline-none focus:border-zinc-500" />
          <button onClick={handleAdd} className="px-3 py-1.5 rounded text-xs font-medium" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>Add</button>
          <button onClick={() => setAdding(false)} className="text-zinc-500 hover:text-zinc-300 text-xs">Cancel</button>
        </div>
      ) : (
        <button onClick={() => setAdding(true)} className="mt-2 px-3 text-xs text-zinc-500 hover:text-zinc-300 transition-colors">+ Add item</button>
      )}
    </div>
  )
}

function ExpenseRow({ exp, currency, canManage, projectId, onRefresh }: { exp: ProductionExpense; currency: string; canManage: boolean; projectId: string; onRefresh: () => void }) {
  const statusColors: Record<string, string> = { pending: '#f59e0b', approved: '#22c55e', rejected: '#ef4444' }
  return (
    <div className="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-zinc-800/30 text-xs group">
      <span className="flex-1 text-zinc-300">{exp.description}</span>
      <span className="text-zinc-400 font-medium">{fmt(exp.amount, currency)}</span>
      {exp.date && <span className="text-zinc-600 text-[10px]">{exp.date}</span>}
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider" style={{ color: statusColors[exp.status] || '#a1a1aa', backgroundColor: `${statusColors[exp.status] || '#a1a1aa'}15` }}>
        {exp.status}
      </span>
      {canManage && exp.status === 'pending' && (
        <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
          <button onClick={async () => { await api.updateExpense(projectId, exp.id, { status: 'approved' }); onRefresh() }} className="text-emerald-500 hover:text-emerald-400" title="Approve">✓</button>
          <button onClick={async () => { await api.updateExpense(projectId, exp.id, { status: 'rejected' }); onRefresh() }} className="text-red-500 hover:text-red-400" title="Reject">✗</button>
        </div>
      )}
      <button onClick={async () => { await api.removeExpense(projectId, exp.id); onRefresh() }} className="text-zinc-600 hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity" title="Delete">×</button>
    </div>
  )
}

/* ------------------------------------------------------------------ main */

type Tab = 'overview' | 'expenses' | 'ai-budget'

export default function Budget() {
  const { project } = useStudio()
  const projectId = project?.id || ''
  const canManage = project?.access?.canManage ?? project?.access?.isOwner ?? true

  const [budget, setBudget] = useState<ProductionBudget | null>(null)
  const [expenses, setExpenses] = useState<ProductionExpense[]>([])
  const [tab, setTab] = useState<Tab>('overview')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Expense form
  const [expDesc, setExpDesc] = useState('')
  const [expAmount, setExpAmount] = useState('')

  // AI Budget
  const [aiResult, setAiResult] = useState<AIBudgetResult | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState('')
  const [selectedScenario, setSelectedScenario] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!projectId) return
    setError('')
    try {
      const b = await api.getBudget(projectId)
      setBudget(b)
    } catch (e: unknown) {
      if ((e as { status?: number }).status === 404) setBudget(null)
      else setError(String((e as Error).message || e))
    }
    try { setExpenses(await api.listExpenses(projectId)) } catch { /* ok */ }
    setLoading(false)
  }, [projectId])

  useEffect(() => { load() }, [load])

  const handleCreate = async () => {
    setLoading(true)
    try {
      const b = await api.createBudget(projectId)
      setBudget(b)
    } catch (e: unknown) { setError(String((e as Error).message || e)) }
    setLoading(false)
  }

  const handleAddExpense = async () => {
    if (!expDesc.trim() || !expAmount) return
    await api.addExpense(projectId, { description: expDesc.trim(), amount: parseFloat(expAmount) || 0 })
    setExpDesc(''); setExpAmount('')
    load()
  }

  const handleGenerateAI = async () => {
    setAiLoading(true); setAiError('')
    try {
      const result = await api.generateAIBudget(projectId, { currency: budget?.currency || 'INR' })
      setAiResult(result)
      if (result.scenarios.length > 0) setSelectedScenario(result.scenarios[0].level)
    } catch (e) {
      setAiError(e instanceof Error ? e.message : 'Could not generate AI budget.')
    } finally { setAiLoading(false) }
  }

  if (loading) return <div className="flex items-center justify-center h-full text-zinc-500 text-sm">Loading budget…</div>
  if (error) return <div className="flex items-center justify-center h-full text-red-400 text-sm">{error}</div>

  /* No budget yet */
  if (!budget) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-4 px-6">
        <div className="text-center max-w-md">
          <h2 className="text-lg font-semibold text-zinc-200 mb-2">Production Budget</h2>
          <p className="text-sm text-zinc-500 mb-6">Track your production budget, manage expenses, and keep your film on budget. Create a budget to get started.</p>
          <button onClick={handleCreate} className="px-6 py-2.5 rounded-lg text-sm font-semibold transition-all hover:opacity-90" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>
            Create Budget
          </button>
        </div>
      </div>
    )
  }

  const currency = budget.currency
  const remaining = budget.totalBudget - budget.totalActual
  const spentPct = pct(budget.totalActual, budget.totalBudget)

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* Header summary */}
      <div className="px-6 pt-5 pb-4 border-b" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-zinc-200">{budget.name}</h2>
          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider" style={{ color: '#d4a84b', backgroundColor: 'rgba(212,168,75,0.12)' }}>
            {budget.status}
          </span>
        </div>

        <div className="grid grid-cols-4 gap-4 mb-3">
          <div>
            <p className="text-[10px] uppercase tracking-wider text-zinc-600 mb-0.5">Total Budget</p>
            <p className="text-lg font-semibold text-zinc-200">{fmt(budget.totalBudget, currency)}</p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-zinc-600 mb-0.5">Estimated</p>
            <p className="text-lg font-semibold text-zinc-300">{fmt(budget.totalEstimated, currency)}</p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-zinc-600 mb-0.5">Actual Spent</p>
            <p className={`text-lg font-semibold ${spentPct > 90 ? 'text-red-400' : 'text-emerald-400'}`}>{fmt(budget.totalActual, currency)}</p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-zinc-600 mb-0.5">Remaining</p>
            <p className={`text-lg font-semibold ${remaining < 0 ? 'text-red-400' : 'text-zinc-200'}`}>{fmt(remaining, currency)}</p>
          </div>
        </div>

        <ProgressBar value={budget.totalActual} max={budget.totalBudget} />
        <p className="text-[10px] text-zinc-600 mt-1 text-right">{spentPct}% of budget used</p>
      </div>

      {/* Tabs */}
      <div className="flex gap-0 border-b" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
        {([['overview', 'Overview'], ['expenses', 'Expenses'], ['ai-budget', 'AI Budget']] as [Tab, string][]).map(([t, label]) => (
          <button key={t} onClick={() => setTab(t)} className="px-5 py-2.5 text-xs font-medium transition-colors" style={{ color: tab === t ? '#d4a84b' : '#71717a', borderBottom: tab === t ? '2px solid #d4a84b' : '2px solid transparent' }}>
            {label}
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {tab === 'overview' && budget.categories.map(cat => (
          <CategorySection key={cat.id} cat={cat} currency={currency} projectId={projectId} onRefresh={load} />
        ))}

        {tab === 'expenses' && (
          <>
            {/* Add expense form */}
            <div className="flex items-center gap-2 mb-4">
              <input value={expDesc} onChange={e => setExpDesc(e.target.value)} placeholder="Expense description" className="flex-1 bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 placeholder:text-zinc-600 outline-none focus:border-zinc-500" />
              <input value={expAmount} onChange={e => setExpAmount(e.target.value)} placeholder="Amount" type="number" className="w-28 bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 text-right outline-none focus:border-zinc-500" />
              <button onClick={handleAddExpense} className="px-4 py-2 rounded-lg text-xs font-medium" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>Add</button>
            </div>

            {expenses.length === 0 && <p className="text-sm text-zinc-600 text-center py-8">No expenses recorded yet.</p>}
            {expenses.map(exp => (
              <ExpenseRow key={exp.id} exp={exp} currency={currency} canManage={canManage} projectId={projectId} onRefresh={load} />
            ))}
          </>
        )}

        {tab === 'ai-budget' && (
          <AIBudgetTab
            result={aiResult}
            loading={aiLoading}
            error={aiError}
            selectedScenario={selectedScenario}
            setSelectedScenario={setSelectedScenario}
            onGenerate={handleGenerateAI}
            currency={currency}
          />
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ AI Budget */

function AIBudgetTab({ result, loading, error, selectedScenario, setSelectedScenario, onGenerate, currency }: {
  result: AIBudgetResult | null; loading: boolean; error: string
  selectedScenario: string | null; setSelectedScenario: (s: string) => void
  onGenerate: () => void; currency: string
}) {
  const scenario = result?.scenarios.find(s => s.level === selectedScenario) ?? null
  const levelColor: Record<string, string> = { low: '#34d399', standard: '#d4a84b', high: '#f87171' }

  return (
    <div className="space-y-4">
      {/* Generate button */}
      {!result && (
        <div className="text-center py-8">
          <p className="text-sm text-zinc-400 mb-4">Analyze your screenplay, cast, locations and shooting days to generate Low, Standard and High budget scenarios with AI.</p>
          <button onClick={onGenerate} disabled={loading}
            className="px-6 py-2.5 rounded-lg text-sm font-semibold transition-all hover:opacity-90 disabled:opacity-50"
            style={{ backgroundColor: '#d4a84b', color: '#09090b' }} data-testid="generate-ai-budget">
            {loading ? 'Generating budget scenarios…' : 'Generate Budget with AI'}
          </button>
        </div>
      )}
      {error && <p className="text-sm text-red-300">{error}</p>}

      {result && (
        <>
          {/* Scenario selector */}
          <div className="flex gap-2">
            {result.scenarios.map(s => (
              <button key={s.level} onClick={() => setSelectedScenario(s.level)}
                className="flex-1 px-4 py-3 rounded-xl border text-center transition-all"
                style={{
                  borderColor: selectedScenario === s.level ? levelColor[s.level] || '#d4a84b' : 'rgba(255,255,255,0.06)',
                  backgroundColor: selectedScenario === s.level ? `${levelColor[s.level] || '#d4a84b'}10` : '#111113',
                }}>
                <p className="text-[10px] uppercase tracking-wider text-zinc-500 mb-1">{s.label || s.level}</p>
                <p className="text-lg font-semibold" style={{ color: levelColor[s.level] || '#d4a84b' }}>{fmt(s.totalBudget, s.currency || currency)}</p>
              </button>
            ))}
          </div>

          {/* Re-generate */}
          <div className="flex justify-end">
            <button onClick={onGenerate} disabled={loading} className="text-xs text-zinc-500 hover:text-zinc-300 transition-colors disabled:opacity-50">
              {loading ? 'Regenerating…' : 'Regenerate scenarios'}
            </button>
          </div>

          {/* Selected scenario detail */}
          {scenario && (
            <div className="space-y-3">
              {scenario.assumptions && (
                <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
                  <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-2">Assumptions</p>
                  <p className="text-xs text-zinc-400 whitespace-pre-line">{scenario.assumptions}</p>
                </div>
              )}

              {scenario.categories.map((cat, ci) => (
                <div key={ci} className="rounded-xl border p-4" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: 'rgba(255,255,255,0.02)' }}>
                  <div className="flex items-center justify-between mb-2">
                    <h3 className="text-sm font-semibold text-zinc-200">{cat.name}</h3>
                    <span className="text-xs font-medium" style={{ color: levelColor[scenario.level] || '#d4a84b' }}>{fmt(cat.subtotal, scenario.currency || currency)}</span>
                  </div>
                  {cat.items.map((item, ii) => (
                    <div key={ii} className="flex items-center gap-3 px-3 py-1.5 text-xs">
                      <span className="flex-1 text-zinc-400">{item.name}</span>
                      {item.rateRequired ? (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-medium" style={{ color: '#f59e0b', backgroundColor: 'rgba(245,158,11,0.1)' }}>Rate Required</span>
                      ) : (
                        <>
                          <span className="text-zinc-600">{item.quantity} {item.unit} × {fmt(item.rate, scenario.currency || currency)}</span>
                          <span className="text-zinc-300 font-medium w-24 text-right">{fmt(item.total, scenario.currency || currency)}</span>
                        </>
                      )}
                      {item.notes && <span className="text-zinc-600 text-[10px]">{item.notes}</span>}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}

          {/* Recommendations */}
          {result.recommendations && result.recommendations.length > 0 && (
            <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(212,168,75,0.2)', backgroundColor: 'rgba(212,168,75,0.05)' }}>
              <p className="text-[10px] font-semibold tracking-widest uppercase mb-2" style={{ color: '#d4a84b' }}>AI Recommendations</p>
              <ul className="space-y-1">
                {result.recommendations.map((r, i) => <li key={i} className="text-xs text-zinc-400">• {r}</li>)}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  )
}
