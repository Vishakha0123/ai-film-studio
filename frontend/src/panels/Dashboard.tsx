import { useCallback, useEffect, useState } from 'react'
import { useStudio } from '../studio'
import * as api from '../api'
import type { DashboardData, ShootDay, ProductionTask, AIProductionPlanResult } from '../types'

/* ------------------------------------------------------------------ helpers */

const fmt = (n: number, currency = 'INR') => {
  try { return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 0 }).format(n) }
  catch { return `${currency} ${n.toLocaleString()}` }
}

const statusColors: Record<string, string> = {
  planned: '#3b82f6', in_progress: '#f59e0b', completed: '#22c55e', cancelled: '#71717a',
  todo: '#71717a', review: '#a855f7', done: '#22c55e',
}

const priorityColors: Record<string, string> = { low: '#71717a', medium: '#3b82f6', high: '#f59e0b', urgent: '#ef4444' }

/* ------------------------------------------------------------------ sub-components */

function StatCard({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <div className="rounded-xl border p-4" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: 'rgba(255,255,255,0.02)' }}>
      <p className="text-[10px] uppercase tracking-wider text-zinc-600 mb-1">{label}</p>
      <p className="text-xl font-semibold" style={{ color: color || '#f4f0ea' }}>{value}</p>
    </div>
  )
}

function ShootDayCard({ day, projectId, onRefresh }: { day: ShootDay; projectId: string; onRefresh: () => void }) {
  const color = statusColors[day.status] || '#71717a'
  return (
    <div className="rounded-xl border p-4 group" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: 'rgba(255,255,255,0.02)' }}>
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-zinc-200">{day.date}</span>
          {day.title && <span className="text-xs text-zinc-400">— {day.title}</span>}
        </div>
        <div className="flex items-center gap-2">
          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider" style={{ color, backgroundColor: `${color}15` }}>
            {day.status.replace('_', ' ')}
          </span>
          <button onClick={async () => { await api.removeShootDay(projectId, day.id); onRefresh() }} className="text-zinc-600 hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity text-sm" title="Remove">×</button>
        </div>
      </div>
      <div className="flex flex-wrap gap-4 text-xs text-zinc-500">
        {day.location && <span>📍 {day.location}</span>}
        {day.callTime && <span>🕒 Call: {day.callTime}</span>}
        {day.wrapTime && <span>🏁 Wrap: {day.wrapTime}</span>}
        {day.scenes.length > 0 && <span>🎬 Scenes: {day.scenes.join(', ')}</span>}
        {day.weather && <span>🌤 {day.weather}</span>}
      </div>
      {day.notes && <p className="text-xs text-zinc-600 mt-2">{day.notes}</p>}
    </div>
  )
}

function TaskRow({ task, projectId, onRefresh }: { task: ProductionTask; projectId: string; onRefresh: () => void }) {
  const color = statusColors[task.status] || '#71717a'
  const pColor = priorityColors[task.priority] || '#71717a'

  const cycleStatus = async () => {
    const next: Record<string, string> = { todo: 'in_progress', in_progress: 'review', review: 'done', done: 'todo' }
    await api.updateTask(projectId, task.id, { status: next[task.status] || 'todo' })
    onRefresh()
  }

  return (
    <div className="flex items-center gap-3 px-3 py-2.5 rounded-lg hover:bg-zinc-800/30 group text-xs">
      <button onClick={cycleStatus} className="w-4 h-4 rounded border flex-shrink-0 flex items-center justify-center transition-colors" style={{ borderColor: color, backgroundColor: task.status === 'done' ? `${color}30` : 'transparent' }}>
        {task.status === 'done' && <span className="text-emerald-400 text-[10px]">✓</span>}
      </button>
      <span className={`flex-1 ${task.status === 'done' ? 'text-zinc-600 line-through' : 'text-zinc-300'}`}>{task.title}</span>
      {task.assignee && <span className="text-zinc-600">{task.assignee}</span>}
      {task.department && <span className="text-zinc-600 text-[10px] uppercase tracking-wider">{task.department}</span>}
      <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase" style={{ color: pColor }}>{task.priority}</span>
      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider" style={{ color, backgroundColor: `${color}15` }}>
        {task.status.replace('_', ' ')}
      </span>
      {task.dueDate && <span className="text-zinc-600 text-[10px]">{task.dueDate}</span>}
      <button onClick={async () => { await api.removeTask(projectId, task.id); onRefresh() }} className="text-zinc-600 hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity" title="Delete">×</button>
    </div>
  )
}

/* ------------------------------------------------------------------ main */

type Tab = 'overview' | 'schedule' | 'tasks' | 'ai-plan'

export default function Dashboard() {
  const { project } = useStudio()
  const projectId = project?.id || ''

  const [data, setData] = useState<DashboardData | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Add shoot day form
  const [dayDate, setDayDate] = useState('')
  const [dayTitle, setDayTitle] = useState('')
  const [dayLocation, setDayLocation] = useState('')

  // Add task form
  const [taskTitle, setTaskTitle] = useState('')
  const [taskPriority, setTaskPriority] = useState('medium')

  // AI Production Plan
  const [aiPlan, setAiPlan] = useState<AIProductionPlanResult | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState('')

  const load = useCallback(async () => {
    if (!projectId) return
    setError('')
    try {
      const d = await api.getDashboard(projectId)
      setData(d)
    } catch (e: unknown) { setError(String((e as Error).message || e)) }
    setLoading(false)
  }, [projectId])

  useEffect(() => { load() }, [load])

  const handleAddDay = async () => {
    if (!dayDate) return
    await api.addShootDay(projectId, { date: dayDate, title: dayTitle, location: dayLocation })
    setDayDate(''); setDayTitle(''); setDayLocation('')
    load()
  }

  const handleAddTask = async () => {
    if (!taskTitle.trim()) return
    await api.addTask(projectId, { title: taskTitle.trim(), priority: taskPriority })
    setTaskTitle(''); setTaskPriority('medium')
    load()
  }

  const handleGeneratePlan = async () => {
    setAiLoading(true); setAiError('')
    try {
      const result = await api.generateProductionPlan(projectId)
      setAiPlan(result)
    } catch (e) {
      setAiError(e instanceof Error ? e.message : 'Could not generate production plan.')
    } finally { setAiLoading(false) }
  }

  if (loading) return <div className="flex items-center justify-center h-full text-zinc-500 text-sm">Loading dashboard…</div>
  if (error) return <div className="flex items-center justify-center h-full text-red-400 text-sm">{error}</div>
  if (!data) return <div className="flex items-center justify-center h-full text-zinc-500 text-sm">No data</div>

  const { shootDays, tasks, budgetSummary } = data
  const completedDays = shootDays.filter(d => d.status === 'completed').length
  const doneTasks = tasks.filter(t => t.status === 'done').length
  const upcomingDays = shootDays.filter(d => d.status === 'planned' || d.status === 'in_progress')
  const hasBudget = budgetSummary && budgetSummary.totalBudget > 0

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* Tabs */}
      <div className="flex gap-0 border-b px-6" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
        {([['overview', 'Overview'], ['schedule', 'Schedule'], ['tasks', 'Tasks'], ['ai-plan', 'AI Plan']] as [Tab, string][]).map(([t, label]) => (
          <button key={t} onClick={() => setTab(t)} className="px-5 py-3 text-xs font-medium transition-colors" style={{ color: tab === t ? '#d4a84b' : '#71717a', borderBottom: tab === t ? '2px solid #d4a84b' : '2px solid transparent' }}>
            {label}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
        {/* ---- Overview ---- */}
        {tab === 'overview' && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <StatCard label="Shoot Days" value={`${completedDays} / ${shootDays.length}`} color="#3b82f6" />
              <StatCard label="Tasks Done" value={`${doneTasks} / ${tasks.length}`} color="#22c55e" />
              {hasBudget && <StatCard label="Spent" value={fmt(budgetSummary.totalActual, budgetSummary.currency)} color={budgetSummary.totalActual > budgetSummary.totalBudget * 0.9 ? '#ef4444' : '#d4a84b'} />}
              {hasBudget && <StatCard label="Remaining" value={fmt(budgetSummary.remaining, budgetSummary.currency)} color={budgetSummary.remaining < 0 ? '#ef4444' : '#22c55e'} />}
            </div>

            {/* Upcoming shoot days */}
            {upcomingDays.length > 0 && (
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 mb-3">Upcoming Shoot Days</h3>
                <div className="space-y-2">
                  {upcomingDays.slice(0, 3).map(d => (
                    <ShootDayCard key={d.id} day={d} projectId={projectId} onRefresh={load} />
                  ))}
                </div>
              </div>
            )}

            {/* Active tasks */}
            {tasks.filter(t => t.status !== 'done').length > 0 && (
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 mb-3">Active Tasks</h3>
                {tasks.filter(t => t.status !== 'done').slice(0, 5).map(t => (
                  <TaskRow key={t.id} task={t} projectId={projectId} onRefresh={load} />
                ))}
              </div>
            )}

            {shootDays.length === 0 && tasks.length === 0 && (
              <div className="text-center py-12">
                <p className="text-sm text-zinc-500 mb-2">Your production dashboard is empty.</p>
                <p className="text-xs text-zinc-600">Add shoot days and tasks from the Schedule and Tasks tabs to get started.</p>
              </div>
            )}
          </>
        )}

        {/* ---- Schedule ---- */}
        {tab === 'schedule' && (
          <>
            <div className="flex items-center gap-2 mb-2">
              <input value={dayDate} onChange={e => setDayDate(e.target.value)} type="date" className="bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 outline-none focus:border-zinc-500" />
              <input value={dayTitle} onChange={e => setDayTitle(e.target.value)} placeholder="Title (optional)" className="flex-1 bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 placeholder:text-zinc-600 outline-none focus:border-zinc-500" />
              <input value={dayLocation} onChange={e => setDayLocation(e.target.value)} placeholder="Location" className="flex-1 bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 placeholder:text-zinc-600 outline-none focus:border-zinc-500" />
              <button onClick={handleAddDay} className="px-4 py-2 rounded-lg text-xs font-medium" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>Add Day</button>
            </div>

            {shootDays.length === 0 && <p className="text-sm text-zinc-600 text-center py-8">No shoot days scheduled yet.</p>}
            <div className="space-y-2">
              {shootDays.map(d => (
                <ShootDayCard key={d.id} day={d} projectId={projectId} onRefresh={load} />
              ))}
            </div>
          </>
        )}

        {/* ---- Tasks ---- */}
        {tab === 'tasks' && (
          <>
            <div className="flex items-center gap-2 mb-2">
              <input value={taskTitle} onChange={e => setTaskTitle(e.target.value)} placeholder="New task title" className="flex-1 bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 placeholder:text-zinc-600 outline-none focus:border-zinc-500" onKeyDown={e => e.key === 'Enter' && handleAddTask()} />
              <select value={taskPriority} onChange={e => setTaskPriority(e.target.value)} className="bg-zinc-800/50 border border-zinc-700 rounded-lg px-3 py-2 text-xs text-zinc-200 outline-none focus:border-zinc-500">
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
              <button onClick={handleAddTask} className="px-4 py-2 rounded-lg text-xs font-medium" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>Add</button>
            </div>

            {tasks.length === 0 && <p className="text-sm text-zinc-600 text-center py-8">No production tasks yet.</p>}
            <div className="space-y-0.5">
              {tasks.map(t => (
                <TaskRow key={t.id} task={t} projectId={projectId} onRefresh={load} />
              ))}
            </div>
          </>
        )}

        {/* ---- AI Production Plan ---- */}
        {tab === 'ai-plan' && (
          <AIProductionPlanTab plan={aiPlan} loading={aiLoading} error={aiError} onGenerate={handleGeneratePlan} />
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ AI Production Plan */

function AIProductionPlanTab({ plan, loading, error, onGenerate }: {
  plan: AIProductionPlanResult | null; loading: boolean; error: string; onGenerate: () => void
}) {
  const GOLD = '#d4a84b'

  if (!plan && !loading) {
    return (
      <div className="text-center py-12">
        <p className="text-sm text-zinc-400 mb-4">Generate a comprehensive production plan from your screenplay, breakdown, and budget data using AI.</p>
        <button onClick={onGenerate} disabled={loading}
          className="px-6 py-2.5 rounded-lg text-sm font-semibold transition-all hover:opacity-90 disabled:opacity-50"
          style={{ backgroundColor: GOLD, color: '#09090b' }} data-testid="generate-ai-plan">
          Generate Production Plan with AI
        </button>
        {error && <p className="text-sm text-red-300 mt-3">{error}</p>}
      </div>
    )
  }

  if (loading) {
    return <div className="text-center py-12 text-sm" style={{ color: GOLD }}>Generating production plan…</div>
  }

  if (error) return <p className="text-sm text-red-300">{error}</p>
  if (!plan) return null

  return (
    <div className="space-y-5">
      {/* Re-generate */}
      <div className="flex justify-end">
        <button onClick={onGenerate} disabled={loading} className="text-xs text-zinc-500 hover:text-zinc-300 transition-colors disabled:opacity-50">
          Regenerate plan
        </button>
      </div>

      {/* Overview */}
      {plan.overview && (
        <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(212,168,75,0.2)', backgroundColor: 'rgba(212,168,75,0.05)' }}>
          <p className="text-[10px] font-semibold tracking-widest uppercase mb-2" style={{ color: GOLD }}>Production Overview</p>
          <div className="space-y-1">
            <p className="text-sm text-zinc-300">{plan.overview.summary}</p>
            <div className="flex flex-wrap gap-4 mt-2 text-[11px] text-zinc-500">
              <span>Duration: <span className="text-zinc-300">{plan.overview.totalDuration}</span></span>
              {plan.overview.startDate && <span>Start: <span className="text-zinc-300">{plan.overview.startDate}</span></span>}
              {plan.overview.endDate && <span>End: <span className="text-zinc-300">{plan.overview.endDate}</span></span>}
            </div>
          </div>
        </div>
      )}

      {/* Milestones */}
      {plan.milestones && plan.milestones.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Milestones</p>
          <div className="space-y-2">
            {plan.milestones.map((m, i) => (
              <div key={i} className="flex items-center gap-3 px-4 py-2.5 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
                <div className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0" style={{ backgroundColor: 'rgba(212,168,75,0.15)', color: GOLD }}>
                  {i + 1}
                </div>
                <div className="flex-1">
                  <p className="text-sm font-medium text-zinc-200">{m.name}</p>
                  {m.status && <p className="text-xs text-zinc-500">{m.status}</p>}
                </div>
                {m.targetDate && <span className="text-xs text-zinc-500">{m.targetDate}</span>}
                {m.phase && <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full" style={{ color: '#8b7cf6', backgroundColor: 'rgba(139,124,246,0.1)' }}>{m.phase}</span>}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tasks */}
      {plan.tasks && plan.tasks.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Suggested Tasks</p>
          <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
            <table className="w-full text-xs">
              <thead>
                <tr style={{ backgroundColor: '#111113' }}>
                  <th className="text-left font-medium text-zinc-500 px-3 py-2">Task</th>
                  <th className="text-left font-medium text-zinc-500 px-3 py-2">Department</th>
                  <th className="text-left font-medium text-zinc-500 px-3 py-2">Priority</th>
                  <th className="text-left font-medium text-zinc-500 px-3 py-2">Phase</th>
                </tr>
              </thead>
              <tbody>
                {plan.tasks.map((t, i) => (
                  <tr key={i} className="border-t" style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
                    <td className="px-3 py-2 text-zinc-300">{t.title}{t.description && <span className="block text-zinc-600">{t.description}</span>}</td>
                    <td className="px-3 py-2 text-zinc-500">{t.department || '—'}</td>
                    <td className="px-3 py-2"><span style={{ color: priorityColors[t.priority] || '#71717a' }}>{t.priority}</span></td>
                    <td className="px-3 py-2 text-zinc-500">{t.phase || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Shoot Schedule */}
      {plan.shootSchedule && plan.shootSchedule.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Suggested Shoot Schedule</p>
          <div className="space-y-2">
            {plan.shootSchedule.map((day, i) => (
              <div key={i} className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-sm font-medium text-zinc-200">Day {day.day}{day.date ? ` · ${day.date}` : ''}</span>
                  <span className="text-xs text-zinc-500">{day.location}</span>
                </div>
                <p className="text-xs text-zinc-400">Scenes: {Array.isArray(day.scenes) ? day.scenes.join(', ') : day.scenes}</p>
                <div className="flex gap-4 mt-1 text-[11px] text-zinc-600">
                  {day.callTime && <span>Call: {day.callTime}</span>}
                  {day.estimatedWrap && <span>Wrap: {day.estimatedWrap}</span>}
                </div>
                {day.notes && <p className="text-[11px] text-zinc-600 mt-1">{day.notes}</p>}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Risks */}
      {plan.risks && plan.risks.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Identified Risks</p>
          <div className="space-y-2">
            {plan.risks.map((r, i) => {
              const riskColor = r.severity === 'high' ? '#ef4444' : r.severity === 'medium' ? '#f59e0b' : '#71717a'
              return (
                <div key={i} className="px-4 py-3 rounded-xl border" style={{ borderColor: `${riskColor}25`, backgroundColor: `${riskColor}08` }}>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-sm font-medium text-zinc-200">{r.risk}</span>
                    <span className="text-[10px] uppercase tracking-wider font-semibold" style={{ color: riskColor }}>{r.severity}</span>
                  </div>
                  {r.phase && <p className="text-xs text-zinc-400">Phase: {r.phase}</p>}
                  {r.mitigation && <p className="text-xs text-zinc-500 mt-1">Mitigation: {r.mitigation}</p>}
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* Approval Requests */}
      {plan.approvals && plan.approvals.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Draft Approval Requests</p>
          <div className="space-y-2">
            {plan.approvals.map((a, i) => (
              <div key={i} className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(139,124,246,0.2)', backgroundColor: 'rgba(139,124,246,0.05)' }}>
                <p className="text-sm font-medium text-zinc-200 mb-1">{a.title}</p>
                {a.description && <p className="text-xs text-zinc-400">{a.description}</p>}
                <div className="flex gap-3 mt-2 text-[11px] text-zinc-500">
                  {a.requiredFrom && <span>Required from: {a.requiredFrom}</span>}
                  {a.deadline && <span>Deadline: {a.deadline}</span>}
                  {a.status && <span>Status: {a.status}</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
