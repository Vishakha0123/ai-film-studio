import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { DEMO_MODE, getTeam, inviteMember, removeMember, updateMember } from '../api'
import { useStudio } from '../studio'
import { fieldCls } from '../components/DirectAI'
import type { Team as TeamT, TeamMember } from '../types'

const GOLD = '#d4a84b'

/**
 * Team Collaboration: the owner (or a director / producer with edit access) invites people by the email they
 * sign in with, gives each a role — director, producer, writer, cinematographer, editor … — and edit or view access.
 * Invited people find the film under Projects after signing in.
 */
export default function Team() {
  const { project, newFilm } = useStudio()
  const [team, setTeam] = useState<TeamT | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('writer')
  const [canEdit, setCanEdit] = useState(true)
  const [busy, setBusy] = useState('')
  const projectId = project?.id
  const navigate = useNavigate()

  const load = useCallback(async () => {
    if (!projectId || DEMO_MODE) return
    try {
      setTeam(await getTeam(projectId))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the team.')
    }
  }, [projectId])
  useEffect(() => { setTeam(null); setError(''); setNotice(''); void load() }, [load])

  const act = async (label: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(label)
    setError('')
    setNotice('')
    try {
      await fn()
      await load()
      if (done) setNotice(done)
      return true
    } catch (e) {
      setError(e instanceof Error ? e.message : 'That didn’t work. Please try again.')
      return false
    } finally {
      setBusy('')
    }
  }

  const invite = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!projectId) return
    const who = email.trim()
    if (await act('invite', () => inviteMember(projectId, who, role, canEdit),
      `Invited ${who}. Ask them to sign in to Cinéma AI at ${window.location.origin} with this email — the film appears under Projects for them to accept.`)) setEmail('')
  }

  /** Leave someone else's film: it's closed here and disappears from Projects. */
  const leave = async (memberId: string) => {
    if (!projectId) return
    setBusy('leave')
    setError('')
    try {
      await removeMember(projectId, memberId)
      newFilm()
      navigate('/projects')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not leave the film.')
      setBusy('')
    }
  }

  if (DEMO_MODE || !projectId) {
    return (
      <Wrap>
        <p className="text-sm text-zinc-500 px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }} data-testid="team-empty">
          {DEMO_MODE ? 'Sign in to work on a film with your team.' : 'Open a film (or start one) first — then invite your director, producer, writers and crew to work on it with you.'}
        </p>
      </Wrap>
    )
  }

  const roles = team?.roles ?? {}
  const label = (r: string) => (r === 'owner' ? 'Owner' : roles[r] ?? r)
  const me = team?.me
  const mine = team?.members.find(m => m.email === me?.email?.toLowerCase())

  return (
    <Wrap subtitle={project?.title}>
      {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
      {notice && <p role="status" className="text-sm" style={{ color: '#10b981' }} data-testid="team-notice">{notice}</p>}

      {me?.canManage && (
        <form onSubmit={e => void invite(e)} className="px-4 py-4 rounded-xl border space-y-3" style={{ borderColor: 'rgba(255,255,255,0.08)', backgroundColor: '#111113' }} data-testid="team-invite">
          <p className="text-sm font-medium" style={{ color: '#f4f0ea' }}>Invite someone</p>
          <div className="grid gap-2 sm:grid-cols-[1fr_170px_130px_auto]">
            <input type="email" required aria-label="Email" placeholder="Their sign-in email (Google)" value={email} onChange={e => setEmail(e.target.value)} className={fieldCls} data-testid="team-email" />
            <select aria-label="Role" value={role} onChange={e => setRole(e.target.value)} className={fieldCls} data-testid="team-role">
              {Object.entries(roles).map(([id, l]) => <option key={id} value={id}>{l}</option>)}
            </select>
            <select aria-label="Access" value={canEdit ? 'edit' : 'view'} onChange={e => setCanEdit(e.target.value === 'edit')} className={fieldCls} data-testid="team-access">
              <option value="edit">Can edit</option>
              <option value="view">Can view</option>
            </select>
            <button type="submit" disabled={!!busy || !email.trim()} className="px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-50" style={{ backgroundColor: GOLD, color: '#09090b' }} data-testid="team-invite-button">
              {busy === 'invite' ? 'Inviting…' : 'Invite'}
            </button>
          </div>
          <p className="text-[11px] text-zinc-500">Directors and producers with edit access can also invite and manage the team. Only the owner can delete the film.</p>
        </form>
      )}

      <div className="rounded-xl border divide-y divide-white/5" style={{ borderColor: 'rgba(255,255,255,0.06)' }} data-testid="team-list">
        {team && (
          <Row email={team.ownerEmail} you={me?.isOwner} right={<span className="text-xs" style={{ color: GOLD }}>Owner · full access</span>} />
        )}
        {team?.members.map(m => (
          <MemberRow key={m.id} m={m} you={m.id === mine?.id} roles={roles} label={label} manage={!!me?.canManage && m.id !== mine?.id} busy={!!busy}
            onChange={change => void act(m.id, () => updateMember(projectId, m.id, change))}
            onRemove={() => void act(m.id, () => removeMember(projectId, m.id), `${m.email} was removed from the team.`)} />
        ))}
        {team && team.members.length === 0 && <p className="px-4 py-4 text-xs text-zinc-500">No one else is on this film yet.</p>}
        {!team && !error && <p className="px-4 py-4 text-xs text-zinc-500">Loading…</p>}
      </div>

      {mine && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
          <span>You're on this film as <span className="text-zinc-300">{label(mine.role)}</span> with {mine.canEdit ? 'edit' : 'view-only'} access.</span>
          <button onClick={() => void leave(mine.id)} disabled={!!busy} className="px-3 py-1.5 rounded-lg border hover:text-red-400" style={{ borderColor: 'rgba(255,255,255,0.08)' }} data-testid="team-leave">
            Leave this film
          </button>
        </div>
      )}
    </Wrap>
  )
}

function Wrap({ subtitle, children }: { subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="h-full overflow-y-auto px-4 sm:px-6 py-8" data-testid="panel-team">
      <div className="max-w-3xl mx-auto space-y-6 animate-fade-up">
        <div>
          <p className="text-xs font-semibold tracking-widest uppercase mb-2" style={{ color: GOLD }}>Production</p>
          <h2 className="text-3xl font-light mb-1" style={{ fontFamily: 'Fraunces, Georgia, serif', color: '#f4f0ea' }}>Team</h2>
          <p className="text-sm text-zinc-500">{subtitle ? `Everyone working on “${subtitle}”.` : 'Directors, producers, writers, cinematographers, editors and every department on one film.'}</p>
        </div>
        {children}
      </div>
    </div>
  )
}

function Row({ email, you, right }: { email: string; you?: boolean; right: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
      <div className="flex items-center gap-3 min-w-0">
        <span className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-semibold flex-shrink-0" style={{ backgroundColor: 'rgba(212,168,75,0.12)', color: GOLD }} aria-hidden>
          {email.slice(0, 1).toUpperCase()}
        </span>
        <span className="text-sm text-zinc-200 truncate">{email}{you && <span className="text-zinc-500"> (you)</span>}</span>
      </div>
      {right}
    </div>
  )
}

function MemberRow({ m, you, roles, label, manage, busy, onChange, onRemove }: {
  m: TeamMember; you: boolean; roles: Record<string, string>; label: (r: string) => string; manage: boolean; busy: boolean
  onChange: (c: { role?: string; canEdit?: boolean }) => void; onRemove: () => void
}) {
  const [confirm, setConfirm] = useState(false)
  const pending = m.status === 'invited'
  return (
    <div data-testid="team-member" data-status={m.status}>
      <Row email={m.email} you={you} right={
        <div className="flex flex-wrap items-center gap-2">
          {pending && <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full" style={{ backgroundColor: 'rgba(249,115,22,0.12)', color: '#fdba74' }} title="They haven't signed in and accepted yet">Invited</span>}
          {manage ? (
            <>
              <select aria-label={`Role of ${m.email}`} value={m.role} disabled={busy} onChange={e => onChange({ role: e.target.value })} className="px-2 py-1 rounded-md border border-zinc-800 bg-zinc-900 text-xs text-zinc-300">
                {Object.entries(roles).map(([id, l]) => <option key={id} value={id}>{l}</option>)}
              </select>
              <select aria-label={`Access of ${m.email}`} value={m.canEdit ? 'edit' : 'view'} disabled={busy} onChange={e => onChange({ canEdit: e.target.value === 'edit' })} className="px-2 py-1 rounded-md border border-zinc-800 bg-zinc-900 text-xs text-zinc-300">
                <option value="edit">Can edit</option>
                <option value="view">Can view</option>
              </select>
              {confirm ? (
                <button onClick={onRemove} disabled={busy} className="px-2 py-1 rounded-md text-xs font-semibold" style={{ backgroundColor: 'rgba(239,68,68,0.15)', color: '#f87171' }}>Remove</button>
              ) : (
                <button onClick={() => setConfirm(true)} aria-label={`Remove ${m.email}`} className="px-2 py-1 rounded-md text-xs text-zinc-500 hover:text-red-400">✕</button>
              )}
            </>
          ) : (
            <span className="text-xs text-zinc-400">{label(m.role)} · {m.canEdit ? 'can edit' : 'can view'}</span>
          )}
        </div>
      } />
    </div>
  )
}
