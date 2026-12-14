import { useCallback, useEffect, useState } from 'react'
import { useStudio } from '../studio'
import * as api from '../api'
import type { DashboardData, ShootDay, ProductionTask } from '../types'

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

type Tab = 'overview' | 'schedule' | 'tasks'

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
        {(['overview', 'schedule', 'tasks'] as Tab[]).map(t => (
          <button key={t} onClick={() => setTab(t)} className="px-5 py-3 text-xs font-medium transition-colors capitalize" style={{ color: tab === t ? '#d4a84b' : '#71717a', borderBottom: tab === t ? '2px solid #d4a84b' : '2px solid transparent' }}>
            {t}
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
      </div>
    </div>
  )
}
