import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, DEMO_MODE, assertCompleted, createProject, getBreakdown, getProject, startBreakdown, suggestLocations, uploadDocument, waitForJob } from '../api'
import { useStudio } from '../studio'
import { Elapsed } from '../lib/useElapsed'
import type { Breakdown as BreakdownT, BreakdownState, Job, LocationSuggestionResult, RevisionImpact } from '../types'

const SCRIPT_ACCEPT = '.pdf,.docx,.txt,.md,.fountain'
const GOLD = '#d4a84b'
const TABS = ['scenes', 'cast', 'locations', 'filming', 'props', 'costumes', 'requirements', 'revisions'] as const
type Tab = (typeof TABS)[number]
const TAB_LABEL: Record<Tab, string> = {
  scenes: 'Scenes', cast: 'Cast', locations: 'Locations', filming: 'Filming', props: 'Props', costumes: 'Costumes', requirements: 'Requirements', revisions: 'Revisions',
}

/** 1.375 → "1 3/8" (scripts are measured in eighths of a page). */
export function formatPages(pages: number): string {
  const whole = Math.floor(pages)
  let eighths = Math.round((pages - whole) * 8)
  let w = whole
  if (eighths === 8) { w += 1; eighths = 0 }
  if (!w && !eighths) return '0'
  return w && eighths ? `${w} ${eighths}/8` : eighths ? `${eighths}/8` : String(w)
}

const scenesList = (ns: number[]) => (ns.length > 8 ? `${ns.slice(0, 8).join(', ')} +${ns.length - 8}` : ns.join(', '))

/**
 * AI Script Breakdown: scenes, cast, locations, props, costumes and production needs from the screenplay —
 * the film's own, or an uploaded script. Each run is a version; Revisions shows what a script change affects.
 */
export default function Breakdown() {
  const { project, setProject, openProject } = useStudio()
  const [state, setState] = useState<BreakdownState | null>(null)
  const [tab, setTab] = useState<Tab>('scenes')
  const [busy, setBusy] = useState('')
  const [since, setSince] = useState<string | null>(null)
  const [error, setError] = useState('')
  /** An older version opened from Revisions (null → the latest) */
  const [viewing, setViewing] = useState<BreakdownT | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const canEdit = project?.access?.canEdit ?? true
  const projectId = project?.id
  /* ---- Filming / Location Suggestions state ---- */
  const [locationResult, setLocationResult] = useState<LocationSuggestionResult | null>(null)
  const [suggestingLocations, setSuggestingLocations] = useState(false)
  const [region, setRegion] = useState({ country: 'India', state: '', city: '' })

  const load = useCallback(async () => {
    if (!projectId || DEMO_MODE) return null
    try {
      const s = await getBreakdown(projectId)
      setState(s)
      return s
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the breakdown.')
      return null
    }
  }, [projectId])

  useEffect(() => { setState(null); setError(''); setViewing(null); void load() }, [load])

  // Someone on the team started a breakdown: follow it until it's done.
  const othersJob = state?.job && !busy ? state.job : null
  useEffect(() => {
    if (!othersJob) return
    const t = setInterval(() => void load(), 2500)
    return () => clearInterval(t)
  }, [othersJob, load])

  const follow = async (id: string, job: Job) => {
    setSince(new Date().toISOString())
    const done = await waitForJob(job, j => setBusy(j.stage || 'Reading the screenplay'))
    assertCompleted(done)
    const s = await getBreakdown(id)
    setState(s)
    setViewing(null)
    if (s.breakdown?.impact && 'summary' in s.breakdown.impact) setTab('revisions')
    else setTab('scenes')
  }

  const run = async (documentId?: string) => {
    if (!projectId) return
    setError('')
    setBusy('Starting')
    try {
      await follow(projectId, await startBreakdown(projectId, documentId))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The breakdown failed. Please try again.')
    } finally {
      setBusy('')
    }
  }

  /** Upload a screenplay (a first script, or a new draft to compare) and break it down. */
  const upload = async (file: File) => {
    setError('')
    setBusy('Uploading the screenplay')
    try {
      let id = projectId
      if (!id) { // no film open: the screenplay starts a project of its own
        const created = await createProject([])
        openProject(created)
        id = created.id
      }
      const doc = await uploadDocument(id, file)
      setBusy('Starting')
      await follow(id, await startBreakdown(id, doc.id))
      if (!projectId) setProject(await getProject(id))
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : 'Could not upload the screenplay.')
    } finally {
      setBusy('')
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const picker = (
    <input ref={fileRef} type="file" accept={SCRIPT_ACCEPT} className="hidden" data-testid="breakdown-file"
      onChange={e => { const f = e.target.files?.[0]; if (f) void upload(f) }} />
  )
  const latest = state?.breakdown ?? null
  const b = viewing ?? latest
  const old = !!viewing && viewing.version !== latest?.version
  const working = busy || (othersJob ? othersJob.stage || 'A team member is breaking down the script' : '')

  return (
    <div className="h-full overflow-y-auto px-4 sm:px-6 py-8" data-testid="panel-breakdown">
      <div className="max-w-4xl mx-auto space-y-6 animate-fade-up">
        {picker}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold tracking-widest uppercase mb-2" style={{ color: GOLD }}>Production</p>
            <h2 className="text-3xl font-light mb-1" style={{ fontFamily: 'Fraunces, Georgia, serif', color: '#f4f0ea' }}>Script Breakdown</h2>
            <p className="text-sm text-zinc-500">
              {b ? `Version ${b.version} · ${b.sourceName} · by ${b.createdBy || 'you'} · ${new Date(b.createdAt).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}`
                : 'Scenes, cast, locations, props, costumes and production needs — read from the screenplay.'}
            </p>
          </div>
          {b && canEdit && !working && !old && (
            <div className="flex flex-wrap gap-2">
              {state?.screenplayAvailable && (
                <button onClick={() => void run()} className="px-3 py-2 rounded-lg text-xs font-medium border" style={{ borderColor: 'rgba(255,255,255,0.1)', color: '#d4d4d8' }} data-testid="breakdown-rerun">
                  Break down the film's screenplay
                </button>
              )}
              <button onClick={() => fileRef.current?.click()} className="px-3 py-2 rounded-lg text-xs font-medium border" style={{ borderColor: 'rgba(212,168,75,0.3)', color: GOLD }} data-testid="breakdown-upload-draft">
                Upload a new draft
              </button>
            </div>
          )}
        </div>

        {DEMO_MODE && <Note>Sign in to break down a screenplay. The demo film has no saved project.</Note>}

        {working && (
          <div className="px-4 py-3 rounded-xl border text-sm" role="status" data-testid="breakdown-working" style={{ borderColor: 'rgba(212,168,75,0.25)', backgroundColor: 'rgba(212,168,75,0.06)', color: GOLD }}>
            {working}… <Elapsed active since={since ?? othersJob?.createdAt ?? null} className="ml-1 opacity-60" />
            <p className="text-xs text-zinc-500 mt-1">A feature-length script takes a few minutes. Scenes that haven't changed since the last breakdown are kept, so later runs are faster.</p>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-red-300" data-testid="breakdown-error">{error}</p>}

        {!DEMO_MODE && !b && !working && state !== null && (
          <Start canEdit={canEdit} screenplay={state.screenplayAvailable} onFilm={() => void run()} onUpload={() => fileRef.current?.click()} />
        )}
        {!DEMO_MODE && !projectId && !working && (
          <Start canEdit screenplay={false} onFilm={() => undefined} onUpload={() => fileRef.current?.click()} />
        )}

        {old && b && (
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl border" data-testid="breakdown-old-version" style={{ borderColor: 'rgba(139,124,246,0.35)', backgroundColor: 'rgba(139,124,246,0.08)' }}>
            <p className="text-sm" style={{ color: '#c4b5fd' }}>You're looking at version {b.version}, an earlier breakdown. The latest is version {latest?.version}.</p>
            <button onClick={() => { setViewing(null); setTab('scenes') }} className="px-4 py-2 rounded-lg text-xs font-semibold" style={{ backgroundColor: '#8b7cf6', color: '#09090b' }} data-testid="breakdown-back-latest">
              Back to the latest
            </button>
          </div>
        )}

        {!old && b?.stale && (
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl border" data-testid="breakdown-stale" style={{ borderColor: 'rgba(249,115,22,0.35)', backgroundColor: 'rgba(249,115,22,0.07)' }}>
            <div>
              <p className="text-sm font-medium" style={{ color: '#fdba74' }}>The screenplay has changed since this breakdown</p>
              <p className="text-xs text-zinc-400">Analyse the changes to see which scenes, characters and locations they affect, and what that means for the budget and schedule.</p>
            </div>
            {canEdit && !working && (
              <button onClick={() => void run()} className="px-4 py-2 rounded-lg text-xs font-semibold" style={{ backgroundColor: GOLD, color: '#09090b' }} data-testid="breakdown-analyse">
                Analyse the changes
              </button>
            )}
          </div>
        )}

        {b && <Totals b={b} />}
        {b && (
          <>
            <div className="flex gap-1 overflow-x-auto border-b" style={{ borderColor: 'rgba(255,255,255,0.06)' }} role="tablist">
              {TABS.map(t => (
                <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} data-testid={`breakdown-tab-${t}`}
                  className="px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 -mb-px transition-colors"
                  style={{ borderColor: tab === t ? GOLD : 'transparent', color: tab === t ? '#f4f0ea' : '#71717a' }}>
                  {TAB_LABEL[t]}{t === 'revisions' && state && state.versions.length > 1 ? ` (${state.versions.length - 1})` : ''}
                </button>
              ))}
            </div>
            {tab === 'scenes' && <ScenesTab b={b} />}
            {tab === 'cast' && <ListTable head={['Character', 'Scenes', 'Pages']} rows={b.data.characters.map(c => [<><span className="font-medium text-zinc-200">{c.name}</span>{c.description && <span className="block text-zinc-500">{c.description}</span>}</>, `${c.scenes.length} · ${scenesList(c.scenes)}`, formatPages(c.pages)])} empty="No characters found." />}
            {tab === 'locations' && <ListTable head={['Location', 'Int/Ext · time', 'Scenes', 'Pages']} rows={b.data.locations.map(l => [<span className="font-medium text-zinc-200">{l.name}</span>, [l.intExt.join('/'), l.times.join(', ')].filter(Boolean).join(' · ') || '—', `${l.scenes.length} · ${scenesList(l.scenes)}`, formatPages(l.pages)])} empty="No locations found." />}
            {tab === 'filming' && projectId && (
              <FilmingTab
                projectId={projectId}
                b={b}
                region={region}
                setRegion={setRegion}
                result={locationResult}
                setResult={setLocationResult}
                loading={suggestingLocations}
                setLoading={setSuggestingLocations}
                canEdit={canEdit}
              />
            )}
            {tab === 'props' && <ListTable head={['Prop', 'Scenes']} rows={b.data.props.map(p => [p.name, scenesList(p.scenes)])} empty="No props listed in the script." />}
            {tab === 'costumes' && <ListTable head={['Character', 'Costume', 'Scenes']} rows={b.data.costumes.map(c => [c.character || '—', c.item, scenesList(c.scenes)])} empty="The script doesn't call for specific costumes." />}
            {tab === 'requirements' && <ListTable head={['Department', 'Need', 'Scenes']} rows={b.data.requirements.map(r => [r.category, r.item, scenesList(r.scenes)])} empty="No special production needs found." />}
            {tab === 'revisions' && projectId && latest && (
              <Revisions projectId={projectId} state={state!} current={b} latest={latest} onView={v => { setViewing(v.version === latest.version ? null : v); setTab('scenes') }} />
            )}
          </>
        )}
      </div>
    </div>
  )
}

function Note({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-zinc-500 px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>{children}</p>
}

function Start({ canEdit, screenplay, onFilm, onUpload }: { canEdit: boolean; screenplay: boolean; onFilm: () => void; onUpload: () => void }) {
  if (!canEdit) return <Note>No breakdown yet. Someone with edit access can make one.</Note>
  return (
    <div className="grid sm:grid-cols-2 gap-3" data-testid="breakdown-start">
      <button onClick={onFilm} disabled={!screenplay} className="text-left px-5 py-5 rounded-xl border transition-all hover:border-zinc-600 disabled:opacity-40 disabled:cursor-not-allowed" style={{ borderColor: 'rgba(255,255,255,0.08)', backgroundColor: '#111113' }} data-testid="breakdown-from-film">
        <p className="text-sm font-medium mb-1" style={{ color: '#f4f0ea' }}>Break down this film's screenplay</p>
        <p className="text-xs text-zinc-500">{screenplay ? 'Uses the screenplay the AI Director wrote (or the full-length scene scripts).' : 'This film has no screenplay yet — write one with the AI Director first.'}</p>
      </button>
      <button onClick={onUpload} className="text-left px-5 py-5 rounded-xl border transition-all hover:opacity-90" style={{ borderColor: 'rgba(212,168,75,0.3)', backgroundColor: 'rgba(212,168,75,0.06)' }} data-testid="breakdown-upload">
        <p className="text-sm font-medium mb-1" style={{ color: GOLD }}>Upload a screenplay</p>
        <p className="text-xs text-zinc-500">PDF, Word, Fountain or text, up to 10 MB. Scene headings (INT. / EXT.) give the best results.</p>
      </button>
    </div>
  )
}

function Totals({ b }: { b: BreakdownT }) {
  const t = b.data.totals
  const est = t.shootDaysEstimate
  const phases = t.productionPhases
  const items: [string, string][] = [
    ['Scenes', String(t.scenes)], ['Pages', formatPages(t.pages)],
    ['Shoot days*', est ? `${est.min}–${est.max}` : String(t.shootDays)],
    ['Cast', String(t.characters)], ['Locations', String(t.locations)], ['Day / night', `${t.dayScenes} / ${t.nightScenes}`],
  ]
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 sm:grid-cols-6 gap-2" data-testid="breakdown-totals">
        {items.map(([k, v]) => (
          <div key={k} className="px-3 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
            <p className="text-lg font-light" style={{ color: '#f4f0ea' }}>{v}</p>
            <p className="text-[10px] uppercase tracking-wider text-zinc-500">{k}</p>
          </div>
        ))}
      </div>

      {est && (
        <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
          <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-2">Shooting Days Estimate</p>
          <div className="flex items-center gap-4">
            <div className="text-center">
              <p className="text-sm text-zinc-400">Min</p>
              <p className="text-xl font-light" style={{ color: '#34d399' }}>{est.min}</p>
            </div>
            <div className="flex-1 h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'rgba(255,255,255,0.06)' }}>
              <div className="h-full rounded-full" style={{ width: `${((est.recommended - est.min) / (est.max - est.min)) * 100}%`, backgroundColor: GOLD, marginLeft: '0' }} />
            </div>
            <div className="text-center">
              <p className="text-sm font-medium" style={{ color: GOLD }}>Recommended</p>
              <p className="text-2xl font-light" style={{ color: GOLD }}>{est.recommended}</p>
            </div>
            <div className="flex-1 h-2 rounded-full overflow-hidden" style={{ backgroundColor: 'rgba(255,255,255,0.06)' }}>
              <div className="h-full rounded-full" style={{ width: '100%', backgroundColor: 'rgba(255,255,255,0.1)' }} />
            </div>
            <div className="text-center">
              <p className="text-sm text-zinc-400">Max</p>
              <p className="text-xl font-light" style={{ color: '#f87171' }}>{est.max}</p>
            </div>
          </div>
          {est.reasoning && <p className="text-xs text-zinc-500 mt-2">{est.reasoning}</p>}
        </div>
      )}

      {phases && (
        <div className="grid grid-cols-3 gap-2">
          {([
            ['Pre-Production', phases.preProduction, '#8b7cf6'],
            ['Principal Photography', phases.principalPhotography, GOLD],
            ['Post-Production', phases.postProduction, '#34d399'],
          ] as const).map(([label, phase, color]) => (
            <div key={label} className="px-3 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
              <p className="text-lg font-light" style={{ color }}>{phase.weeks} weeks</p>
              <p className="text-[10px] uppercase tracking-wider text-zinc-500">{label}</p>
              {phase.notes && <p className="text-[11px] text-zinc-600 mt-1">{phase.notes}</p>}
            </div>
          ))}
        </div>
      )}

      <p className="text-[11px] text-zinc-600">
        {est ? `*Estimated range based on ${t.scenes} scenes across ${t.locations} locations with ${t.characters} cast members.`
          : `*A rough guide at about ${t.pagesPerDay} pages a day. Your real schedule depends on set-ups, locations and cast availability.`}
      </p>
    </div>
  )
}

function Chips({ label, items, color = '#a1a1aa' }: { label: string; items: string[]; color?: string }) {
  if (!items.length) return null
  return (
    <div className="flex flex-wrap items-center gap-1">
      <span className="text-[10px] uppercase tracking-wider text-zinc-600 mr-1">{label}</span>
      {items.map(i => <span key={i} className="text-[11px] px-2 py-0.5 rounded-full" style={{ backgroundColor: 'rgba(255,255,255,0.05)', color }}>{i}</span>)}
    </div>
  )
}

function ScenesTab({ b }: { b: BreakdownT }) {
  return (
    <div className="space-y-2" data-testid="breakdown-scenes">
      {b.data.scenes.map(s => (
        <article key={s.number} className="px-4 py-3 rounded-xl border space-y-2" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }} data-testid="breakdown-scene">
          <div className="flex items-start justify-between gap-3">
            <p className="text-sm font-medium" style={{ color: '#f4f0ea' }}><span style={{ color: GOLD }}>{s.number}.</span> {s.heading}</p>
            <span className="text-[11px] text-zinc-500 whitespace-nowrap">{formatPages(s.pages)} pg</span>
          </div>
          {s.summary && <p className="text-xs text-zinc-400">{s.summary}</p>}
          <Chips label="Cast" items={s.characters} color="#e4e4e7" />
          {s.extras && <Chips label="Extras" items={[s.extras]} />}
          <Chips label="Props" items={s.props} />
          <Chips label="Costume" items={s.costumes.map(c => (c.character ? `${c.character}: ${c.item}` : c.item))} />
          <Chips label="Needs" items={s.requirements.map(r => `${r.category}: ${r.item}`)} color="#fdba74" />
        </article>
      ))}
    </div>
  )
}

function ListTable({ head, rows, empty }: { head: string[]; rows: React.ReactNode[][]; empty: string }) {
  if (!rows.length) return <Note>{empty}</Note>
  return (
    <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
      <table className="w-full text-xs">
        <thead><tr style={{ backgroundColor: '#111113' }}>{head.map(h => <th key={h} className="text-left font-medium text-zinc-500 px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t" style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
              {r.map((c, j) => <td key={j} className="px-3 py-2 align-top text-zinc-400">{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ---------------------------------------------------------------- Filming: Location Suggestions & Schedule */

function FilmingTab({ projectId, b, region, setRegion, result, setResult, loading, setLoading, canEdit }: {
  projectId: string; b: BreakdownT
  region: { country: string; state: string; city: string }; setRegion: (r: { country: string; state: string; city: string }) => void
  result: LocationSuggestionResult | null; setResult: (r: LocationSuggestionResult | null) => void
  loading: boolean; setLoading: (v: boolean) => void; canEdit: boolean
}) {
  const [error, setError] = useState('')

  const handleSuggest = async () => {
    if (!region.country || !region.state) return
    setLoading(true); setError('')
    try {
      const r = await suggestLocations(projectId, region)
      setResult(r)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not get location suggestions.')
    } finally { setLoading(false) }
  }

  return (
    <div className="space-y-4" data-testid="filming-tab">
      {/* Region input */}
      <div className="px-4 py-4 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
        <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-3">Production Region</p>
        <div className="grid grid-cols-3 gap-3 mb-3">
          <div>
            <label className="text-[11px] text-zinc-500 block mb-1">Country</label>
            <input value={region.country} onChange={e => setRegion({ ...region, country: e.target.value })}
              className="w-full px-3 py-2 rounded-lg text-sm border" placeholder="India"
              style={{ backgroundColor: '#09090b', borderColor: 'rgba(255,255,255,0.1)', color: '#f4f0ea' }} />
          </div>
          <div>
            <label className="text-[11px] text-zinc-500 block mb-1">State / Region</label>
            <input value={region.state} onChange={e => setRegion({ ...region, state: e.target.value })}
              className="w-full px-3 py-2 rounded-lg text-sm border" placeholder="Maharashtra"
              style={{ backgroundColor: '#09090b', borderColor: 'rgba(255,255,255,0.1)', color: '#f4f0ea' }} />
          </div>
          <div>
            <label className="text-[11px] text-zinc-500 block mb-1">City</label>
            <input value={region.city} onChange={e => setRegion({ ...region, city: e.target.value })}
              className="w-full px-3 py-2 rounded-lg text-sm border" placeholder="Mumbai"
              style={{ backgroundColor: '#09090b', borderColor: 'rgba(255,255,255,0.1)', color: '#f4f0ea' }} />
          </div>
        </div>
        {canEdit && (
          <button onClick={() => void handleSuggest()} disabled={loading || !region.country || !region.state}
            className="px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
            style={{ backgroundColor: GOLD, color: '#09090b' }} data-testid="suggest-locations-btn">
            {loading ? 'Analyzing locations…' : 'Suggest Filming Locations'}
          </button>
        )}
        {error && <p className="text-xs text-red-300 mt-2">{error}</p>}
      </div>

      {/* Script Locations summary */}
      <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
        <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-2">Script Locations ({b.data.locations.length})</p>
        <div className="flex flex-wrap gap-1.5">
          {b.data.locations.map(l => (
            <span key={l.name} className="text-[11px] px-2 py-1 rounded-full" style={{ backgroundColor: 'rgba(212,168,75,0.1)', color: GOLD }}>
              {l.name} ({l.scenes.length} sc)
            </span>
          ))}
        </div>
      </div>

      {/* AI Location Suggestions */}
      {result && (
        <>
          {result.locationSuggestions.length > 0 && (
            <div className="space-y-3">
              <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500">Filming Location Suggestions</p>
              {result.locationSuggestions.map((loc, i) => (
                <div key={i} className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(212,168,75,0.15)', backgroundColor: '#111113' }}>
                  <p className="text-sm font-medium mb-1" style={{ color: '#f4f0ea' }}>{loc.scriptLocation}</p>
                  <div className="space-y-1.5 ml-3">
                    {loc.suggestedLocations.map((s, j) => (
                      <p key={j} className="text-xs text-zinc-400">• <span className="text-zinc-300">{s.name}</span> — {s.city}, {s.state}{s.why ? ` · ${s.why}` : ''}</p>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-3 mt-2 text-[11px]">
                    {loc.permits && <span className="text-zinc-500">Permits: <span className="text-zinc-300">{loc.permits}</span></span>}
                    {loc.estimatedCost && <span className="text-zinc-500">Est. cost: <span style={{ color: GOLD }}>{loc.estimatedCost}</span></span>}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Shooting Days from AI */}
          {result.shootingDays && (
            <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
              <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-2">AI Shooting Days Estimate</p>
              <div className="flex items-center gap-6">
                <div className="text-center">
                  <p className="text-xs text-zinc-500">Min</p>
                  <p className="text-xl font-light" style={{ color: '#34d399' }}>{result.shootingDays.min}</p>
                </div>
                <div className="text-center">
                  <p className="text-xs font-medium" style={{ color: GOLD }}>Recommended</p>
                  <p className="text-2xl font-light" style={{ color: GOLD }}>{result.shootingDays.recommended}</p>
                </div>
                <div className="text-center">
                  <p className="text-xs text-zinc-500">Max</p>
                  <p className="text-xl font-light" style={{ color: '#f87171' }}>{result.shootingDays.max}</p>
                </div>
              </div>
              {result.shootingDays.reasoning && <p className="text-xs text-zinc-500 mt-2">{result.shootingDays.reasoning}</p>}
            </div>
          )}

          {/* Production Phases from AI */}
          {result.productionPhases && (
            <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)', backgroundColor: '#111113' }}>
              <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500 mb-2">Production Timeline</p>
              <div className="grid grid-cols-3 gap-3">
                {([
                  ['Pre-Production', result.productionPhases.preProduction, '#8b7cf6'],
                  ['Principal Photography', result.productionPhases.principalPhotography, GOLD],
                  ['Post-Production', result.productionPhases.postProduction, '#34d399'],
                ] as const).map(([label, phase, color]) => (
                  <div key={label} className="text-center">
                    <p className="text-lg font-light" style={{ color }}>{phase.weeks} wks</p>
                    <p className="text-[10px] uppercase tracking-wider text-zinc-500">{label}</p>
                    {phase.notes && <p className="text-[11px] text-zinc-600 mt-1">{phase.notes}</p>}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Shooting Schedule */}
          {result.shootingSchedule && result.shootingSchedule.length > 0 && (
            <div className="space-y-2">
              <p className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500">Suggested Shooting Schedule</p>
              <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
                <table className="w-full text-xs">
                  <thead>
                    <tr style={{ backgroundColor: '#111113' }}>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Day</th>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Location</th>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Scenes</th>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Call Time</th>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Est. Wrap</th>
                      <th className="text-left font-medium text-zinc-500 px-3 py-2">Notes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.shootingSchedule.map((entry, i) => (
                      <tr key={i} className="border-t" style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
                        <td className="px-3 py-2 text-zinc-300 whitespace-nowrap">{entry.day}{entry.date ? ` · ${entry.date}` : ''}</td>
                        <td className="px-3 py-2 text-zinc-400">{entry.location}</td>
                        <td className="px-3 py-2 text-zinc-400">{Array.isArray(entry.scenes) ? entry.scenes.join(', ') : entry.scenes}</td>
                        <td className="px-3 py-2 text-zinc-400">{entry.callTime || '—'}</td>
                        <td className="px-3 py-2 text-zinc-400">{entry.estimatedWrap || '—'}</td>
                        <td className="px-3 py-2 text-zinc-500">{entry.notes || ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- Script Revision Intelligence */

function Revisions({ projectId, state, current, latest, onView }: {
  projectId: string; state: BreakdownState; current: BreakdownT; latest: BreakdownT; onView: (b: BreakdownT) => void
}) {
  const [version, setVersion] = useState(current.version)
  const [shown, setShown] = useState<BreakdownT>(current)
  const [error, setError] = useState('')
  useEffect(() => { setVersion(current.version); setShown(current) }, [current])
  const pick = async (v: number) => {
    setVersion(v)
    setError('')
    if (v === current.version) return setShown(current)
    if (v === latest.version) return setShown(latest)
    try {
      const s = await getBreakdown(projectId, v)
      if (s.breakdown) setShown(s.breakdown)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load that version.')
    }
  }
  if (state.versions.length < 2) {
    return <Note>This is the first breakdown. When the screenplay changes, break it down again (or upload the new draft) and this tab shows exactly what the revision affects.</Note>
  }
  const impact = 'summary' in shown.impact ? (shown.impact as RevisionImpact) : null
  return (
    <div className="grid md:grid-cols-[180px_1fr] gap-4" data-testid="breakdown-revisions">
      <ol className="space-y-1">
        {state.versions.map(v => (
          <li key={v.version}>
            <button onClick={() => void pick(v.version)} className="w-full text-left px-3 py-2 rounded-lg text-xs transition-all"
              style={{ backgroundColor: version === v.version ? 'rgba(255,255,255,0.07)' : undefined, color: version === v.version ? '#f4f0ea' : '#a1a1aa' }}>
              <span className="font-medium">Version {v.version}</span>
              <span className="block text-[11px] text-zinc-500">{new Date(v.createdAt).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} · {v.createdBy || '—'}</span>
            </button>
          </li>
        ))}
      </ol>
      <div className="space-y-4">
        {error && <p role="alert" className="text-xs text-red-300">{error}</p>}
        <VersionCard b={shown} open={shown.version === current.version} latest={shown.version === latest.version} onView={() => onView(shown)} />
        {!impact ? <Note>Version {shown.version} is the first breakdown — there's nothing earlier to compare it with.</Note> : <Impact impact={impact} />}
      </div>
    </div>
  )
}

/** What a version holds, with a button to open its scenes, cast and lists. */
function VersionCard({ b, open, latest, onView }: { b: BreakdownT; open: boolean; latest: boolean; onView: () => void }) {
  const t = b.data.totals
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.08)', backgroundColor: '#111113' }} data-testid="version-card">
      <div>
        <p className="text-sm font-medium" style={{ color: '#f4f0ea' }}>Version {b.version}{latest ? ' (latest)' : ''} · {b.sourceName}</p>
        <p className="text-xs text-zinc-500">{t.scenes} scene{t.scenes === 1 ? '' : 's'} · {formatPages(t.pages)} pages · {t.characters} cast · {t.locations} location{t.locations === 1 ? '' : 's'} · by {b.createdBy || '—'}</p>
      </div>
      {!open && (
        <button onClick={onView} className="px-3 py-2 rounded-lg text-xs font-medium border" style={{ borderColor: 'rgba(212,168,75,0.3)', color: GOLD }} data-testid="version-view">
          {latest ? 'Back to the latest' : 'View this version'}
        </button>
      )}
    </div>
  )
}

function Impact({ impact }: { impact: RevisionImpact }) {
  const p = impact.production
  const rows: [string, string, string][] = [
    ['Scenes', String(p.scenes.before), String(p.scenes.after)],
    ['Pages', formatPages(p.pages.before), formatPages(p.pages.after)],
    ['Shoot days (rough)', String(p.shootDays.before), String(p.shootDays.after)],
    ['Cast', String(p.characters.before), String(p.characters.after)],
    ['Locations', String(p.locations.before), String(p.locations.after)],
    ['Night scenes', String(p.nightScenes.before), String(p.nightScenes.after)],
  ]
  return (
    <div className="space-y-4" data-testid="revision-impact">
      <div className="px-4 py-3 rounded-xl border" style={{ borderColor: 'rgba(212,168,75,0.25)', backgroundColor: 'rgba(212,168,75,0.05)' }}>
        <p className="text-[10px] uppercase tracking-wider mb-1" style={{ color: GOLD }}>Version {impact.fromVersion} → {impact.toVersion}</p>
        <p className="text-sm" style={{ color: '#f4f0ea' }} data-testid="revision-summary">{impact.summary}</p>
      </div>

      <Section title="Scenes">
        {impact.scenes.changed.map(s => (
          <Line key={`c${s.number}`} tone="change" text={`Scene ${s.number}${s.before !== s.number ? ` (was ${s.before})` : ''} — ${s.heading}`} detail={s.changes.join(' · ')} />
        ))}
        {impact.scenes.added.map(s => <Line key={`a${s.number}`} tone="add" text={`New scene ${s.number} — ${s.heading}`} />)}
        {impact.scenes.removed.map(s => <Line key={`r${s.number}`} tone="remove" text={`Removed scene ${s.number} — ${s.heading}`} />)}
        {!impact.scenes.changed.length && !impact.scenes.added.length && !impact.scenes.removed.length && <p className="text-xs text-zinc-500">No scene changes.</p>}
        {impact.scenes.unchanged > 0 && <p className="text-[11px] text-zinc-600">{impact.scenes.unchanged} scene{impact.scenes.unchanged === 1 ? '' : 's'} unchanged.</p>}
      </Section>

      <div className="grid sm:grid-cols-2 gap-4">
        <Section title="Characters affected">
          {impact.characters.added.map(n => <Line key={`a${n}`} tone="add" text={`${n} (new)`} />)}
          {impact.characters.removed.map(n => <Line key={`r${n}`} tone="remove" text={`${n} (no longer in the script)`} />)}
          {impact.characters.affected.filter(a => !impact.characters.added.includes(a.name) && !impact.characters.removed.includes(a.name)).map(a => (
            <Line key={a.name} tone="change" text={a.name} detail={a.scenes.length ? `Scenes ${a.scenes.join(', ')}` : 'In a removed scene'} />
          ))}
          {!impact.characters.affected.length && !impact.characters.removed.length && <p className="text-xs text-zinc-500">None.</p>}
        </Section>
        <Section title="Locations affected">
          {impact.locations.added.map(n => <Line key={`a${n}`} tone="add" text={`${n} (new)`} />)}
          {impact.locations.removed.map(n => <Line key={`r${n}`} tone="remove" text={`${n} (no longer used)`} />)}
          {impact.locations.affected.filter(a => !impact.locations.added.includes(a.name) && !impact.locations.removed.includes(a.name)).map(a => (
            <Line key={a.name} tone="change" text={a.name} detail={a.scenes.length ? `Scenes ${a.scenes.join(', ')}` : 'In a removed scene'} />
          ))}
          {!impact.locations.affected.length && !impact.locations.removed.length && <p className="text-xs text-zinc-500">None.</p>}
        </Section>
      </div>

      {(impact.props.added.length + impact.props.removed.length + impact.costumes.added.length + impact.costumes.removed.length + impact.requirements.added.length + impact.requirements.removed.length) > 0 && (
        <Section title="Props, costumes and production needs">
          {[...impact.props.added.map(x => ['add', `Prop: ${x}`]), ...impact.costumes.added.map(x => ['add', `Costume: ${x}`]), ...impact.requirements.added.map(x => ['add', x]),
            ...impact.props.removed.map(x => ['remove', `Prop: ${x}`]), ...impact.costumes.removed.map(x => ['remove', `Costume: ${x}`]), ...impact.requirements.removed.map(x => ['remove', x])]
            .map(([tone, text]) => <Line key={tone + text} tone={tone as 'add' | 'remove'} text={text} />)}
        </Section>
      )}

      <div className="grid sm:grid-cols-2 gap-4">
        <Section title="Budget impact">
          {impact.budget.length ? impact.budget.map(t => <Line key={t} tone="note" text={t} />) : <p className="text-xs text-zinc-500">No budget changes expected.</p>}
        </Section>
        <Section title="Schedule impact">
          {impact.schedule.length ? impact.schedule.map(t => <Line key={t} tone="note" text={t} />) : <p className="text-xs text-zinc-500">No schedule changes expected.</p>}
        </Section>
      </div>

      <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'rgba(255,255,255,0.06)' }}>
        <table className="w-full text-xs">
          <thead><tr style={{ backgroundColor: '#111113' }}><th className="text-left font-medium text-zinc-500 px-3 py-2">Production</th><th className="text-right font-medium text-zinc-500 px-3 py-2">Before</th><th className="text-right font-medium text-zinc-500 px-3 py-2">After</th></tr></thead>
          <tbody>
            {rows.map(([k, a, c]) => (
              <tr key={k} className="border-t" style={{ borderColor: 'rgba(255,255,255,0.05)' }}>
                <td className="px-3 py-1.5 text-zinc-400">{k}</td><td className="px-3 py-1.5 text-right text-zinc-500">{a}</td>
                <td className="px-3 py-1.5 text-right" style={{ color: a === c ? '#a1a1aa' : '#f4f0ea' }}>{c}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1.5">
      <h3 className="text-[10px] font-semibold tracking-widest uppercase text-zinc-500">{title}</h3>
      {children}
    </section>
  )
}

const TONE = { add: ['+', '#34d399'], remove: ['−', '#f87171'], change: ['~', '#fbbf24'], note: ['•', GOLD] } as const

function Line({ tone, text, detail }: { tone: keyof typeof TONE; text: string; detail?: string }) {
  const [mark, color] = TONE[tone]
  return (
    <p className="text-xs leading-relaxed flex gap-2" data-tone={tone}>
      <span className="font-semibold w-3 flex-shrink-0" style={{ color }} aria-hidden>{mark}</span>
      <span className="text-zinc-300">{text}{detail && <span className="block text-zinc-500">{detail}</span>}</span>
    </p>
  )
}
