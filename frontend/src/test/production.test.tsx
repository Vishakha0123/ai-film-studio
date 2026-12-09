import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { StudioContext, type StudioContextValue } from '../studio'
import { DEFAULT_PREFERENCES, FILM_PROJECT, type BreakdownState, type ProjectData, type RevisionImpact, type Team as TeamT } from '../types'

const api = vi.hoisted(() => ({
  getBreakdown: vi.fn(), startBreakdown: vi.fn(), waitForJob: vi.fn(), uploadDocument: vi.fn(), createProject: vi.fn(), getProject: vi.fn(),
  getTeam: vi.fn(), inviteMember: vi.fn(), updateMember: vi.fn(), removeMember: vi.fn(),
  listProjects: vi.fn(), listInvitations: vi.fn(), acceptInvitation: vi.fn(), declineInvitation: vi.fn(),
}))
vi.mock('../api', async orig => ({ ...(await orig<typeof import('../api')>()), ...api, DEMO_MODE: false }))

import Breakdown, { formatPages } from '../panels/Breakdown'
import Team from '../panels/Team'
import ProjectsPage from '../screens/Projects'

const OWNER = { role: 'owner', canEdit: true, canManage: true, isOwner: true }
const project = (access = OWNER): ProjectData => ({ id: 'p1', title: 'Bus Stand', genre: 'Drama', status: 'planned', memory: FILM_PROJECT, assets: [], access })

function show(ui: React.ReactElement, p: ProjectData | null = project()) {
  const value: StudioContextValue = {
    project: p, setProject: vi.fn(), refreshProject: vi.fn(), openProject: vi.fn(), newFilm: vi.fn(),
    preferences: DEFAULT_PREFERENCES, setPreferences: vi.fn(),
  }
  return render(<MemoryRouter><StudioContext.Provider value={value}>{ui}</StudioContext.Provider></MemoryRouter>)
}

const scene = (number: number, heading: string, extra = {}) => ({
  number, heading, intExt: heading.startsWith('EXT') ? 'EXT' : 'INT', location: heading.split('. ')[1].split(' - ')[0], time: heading.split(' - ').pop()!,
  summary: `Scene ${number} happens.`, characters: ['MEERA', 'ARJUN'], extras: '', props: ['phone'], costumes: [], requirements: [], pages: 0.375, ...extra,
})

const IMPACT: RevisionImpact = {
  fromVersion: 1, toVersion: 2, summary: '1 scene changed, 1 added. 3 characters and 2 locations affected.',
  scenes: { added: [{ number: 4, heading: 'EXT. RAILWAY STATION - NIGHT' }], removed: [], changed: [{ number: 2, heading: 'EXT. BUS STAND - NIGHT', before: 2, changes: ['Time: DAY → NIGHT'] }], unchanged: 2 },
  characters: { added: ['RAVI'], removed: [], affected: [{ name: 'ARJUN', scenes: [2] }, { name: 'RAVI', scenes: [4] }] },
  locations: { added: ['RAILWAY STATION'], removed: [], affected: [{ name: 'BUS STAND', scenes: [2] }, { name: 'RAILWAY STATION', scenes: [4] }] },
  props: { added: ['letter'], removed: [] }, costumes: { added: [], removed: [] }, requirements: { added: ['Special effects: Rain'], removed: [] },
  production: { scenes: { before: 3, after: 4 }, pages: { before: 1.125, after: 1.5 }, shootDays: { before: 1, after: 1 }, characters: { before: 3, after: 4 },
    locations: { before: 3, after: 4 }, nightScenes: { before: 1, after: 3 }, exteriors: { before: 1, after: 2 } },
  budget: ['New location “RAILWAY STATION”: location fee, permits and a unit move.', 'New character RAVI: casting, fee and costume.'],
  schedule: ['Scene 2 moved from DAY to NIGHT.'],
}

function state(over: Partial<BreakdownState> = {}, stale = false): BreakdownState {
  return {
    breakdown: {
      version: 2, source: 'screenplay', sourceName: 'Film screenplay', createdBy: 'writer@studio.in', createdAt: '2026-12-08T10:00:00Z', stale, impact: IMPACT,
      data: {
        scenes: [scene(1, 'INT. KITCHEN - DAY'), scene(2, 'EXT. BUS STAND - NIGHT', { requirements: [{ category: 'Special effects', item: 'Rain' }] })],
        characters: [{ name: 'MEERA', description: 'The lead', scenes: [1, 2], pages: 0.75 }],
        locations: [{ name: 'BUS STAND', intExt: ['EXT'], times: ['NIGHT'], scenes: [2], pages: 0.375 }],
        props: [{ name: 'phone', scenes: [1, 2] }], costumes: [], requirements: [{ category: 'Special effects', item: 'Rain', scenes: [2] }],
        totals: { scenes: 2, pages: 0.75, characters: 1, locations: 2, dayScenes: 1, nightScenes: 1, interiors: 1, exteriors: 1, shootDays: 1, pagesPerDay: 4 },
      },
    },
    versions: [
      { version: 2, source: 'screenplay', sourceName: 'Film screenplay', createdBy: 'writer@studio.in', createdAt: '2026-12-08T10:00:00Z', summary: IMPACT.summary, scenes: 4 },
      { version: 1, source: 'screenplay', sourceName: 'Film screenplay', createdBy: 'owner@studio.in', createdAt: '2026-12-07T10:00:00Z', summary: '', scenes: 3 },
    ],
    screenplayAvailable: true, job: null, ...over,
  }
}

beforeEach(() => { Object.values(api).forEach(f => f.mockReset()) })

describe('Script Breakdown', () => {
  it('counts pages in eighths', () => {
    expect(formatPages(1.375)).toBe('1 3/8')
    expect(formatPages(0.125)).toBe('1/8')
    expect(formatPages(2)).toBe('2')
    expect(formatPages(0.9999)).toBe('1')
  })

  it('offers the film’s screenplay or an upload when there is no breakdown yet', async () => {
    api.getBreakdown.mockResolvedValue({ breakdown: null, versions: [], screenplayAvailable: true, job: null })
    api.startBreakdown.mockResolvedValue({ id: 'j1', status: 'queued' })
    api.waitForJob.mockResolvedValue({ id: 'j1', status: 'completed', task: 'breakdown' })
    show(<Breakdown />)
    await userEvent.click(await screen.findByTestId('breakdown-from-film'))
    expect(api.startBreakdown).toHaveBeenCalledWith('p1', undefined)
    expect(screen.getByTestId('breakdown-upload')).toBeInTheDocument()
  })

  it('uploads a screenplay and breaks it down', async () => {
    api.getBreakdown.mockResolvedValueOnce({ breakdown: null, versions: [], screenplayAvailable: false, job: null }).mockResolvedValue(state())
    api.uploadDocument.mockResolvedValue({ id: 'd1' })
    api.startBreakdown.mockResolvedValue({ id: 'j1', status: 'queued' })
    api.waitForJob.mockResolvedValue({ id: 'j1', status: 'completed', task: 'breakdown' })
    show(<Breakdown />)
    await screen.findByTestId('breakdown-start')
    const file = new File(['INT. KITCHEN - DAY'], 'bus.fountain', { type: 'text/plain' })
    await userEvent.upload(screen.getByTestId('breakdown-file'), file)
    await waitFor(() => expect(api.startBreakdown).toHaveBeenCalledWith('p1', 'd1'))
    expect(api.uploadDocument).toHaveBeenCalledWith('p1', file)
    expect(await screen.findByTestId('revision-impact')).toBeInTheDocument() // a second version opens on what changed
  })

  it('shows scenes, cast, locations and the production lists', async () => {
    api.getBreakdown.mockResolvedValue(state())
    show(<Breakdown />)
    const scenes = await screen.findAllByTestId('breakdown-scene')
    expect(scenes).toHaveLength(2)
    expect(scenes[1]).toHaveTextContent('EXT. BUS STAND - NIGHT')
    expect(scenes[1]).toHaveTextContent('Special effects: Rain')
    expect(screen.getByTestId('breakdown-totals')).toHaveTextContent('Shoot days*')
    await userEvent.click(screen.getByTestId('breakdown-tab-cast'))
    expect(screen.getByText('MEERA')).toBeInTheDocument()
    expect(screen.getByText('The lead')).toBeInTheDocument()
    await userEvent.click(screen.getByTestId('breakdown-tab-locations'))
    expect(screen.getByText('BUS STAND')).toBeInTheDocument()
    await userEvent.click(screen.getByTestId('breakdown-tab-requirements'))
    expect(screen.getByText('Rain')).toBeInTheDocument()
  })
})

describe('Script Revision Intelligence', () => {
  it('warns when the screenplay changed and analyses the changes', async () => {
    api.getBreakdown.mockResolvedValue(state({}, true))
    api.startBreakdown.mockResolvedValue({ id: 'j2', status: 'queued' })
    api.waitForJob.mockResolvedValue({ id: 'j2', status: 'completed', task: 'breakdown' })
    show(<Breakdown />)
    expect(await screen.findByTestId('breakdown-stale')).toHaveTextContent('The screenplay has changed')
    await userEvent.click(screen.getByTestId('breakdown-analyse'))
    expect(api.startBreakdown).toHaveBeenCalledWith('p1', undefined)
  })

  it('lists the affected scenes, characters, locations, budget and schedule', async () => {
    api.getBreakdown.mockResolvedValue(state())
    show(<Breakdown />)
    await userEvent.click(await screen.findByTestId('breakdown-tab-revisions'))
    const impact = screen.getByTestId('revision-impact')
    expect(within(impact).getByTestId('revision-summary')).toHaveTextContent('1 scene changed, 1 added.')
    expect(impact).toHaveTextContent('Scene 2 — EXT. BUS STAND - NIGHT')
    expect(impact).toHaveTextContent('Time: DAY → NIGHT')
    expect(impact).toHaveTextContent('New scene 4 — EXT. RAILWAY STATION - NIGHT')
    expect(impact).toHaveTextContent('RAVI (new)')
    expect(impact).toHaveTextContent('RAILWAY STATION (new)')
    expect(impact).toHaveTextContent('New character RAVI: casting, fee and costume.')
    expect(impact).toHaveTextContent('Scene 2 moved from DAY to NIGHT.')
    expect(impact).toHaveTextContent('Prop: letter')
  })

  it('opens an earlier version from Revisions and goes back to the latest', async () => {
    const v1 = state().breakdown!
    const older = { ...v1, version: 1, sourceName: 'script-v1.txt', impact: {}, data: { ...v1.data, scenes: [scene(1, 'INT. TEMPLE - EVENING')], totals: { ...v1.data.totals, scenes: 1 } } }
    api.getBreakdown.mockImplementation((_id: string, version?: number) =>
      Promise.resolve(version === 1 ? { ...state(), breakdown: older } : state()))
    show(<Breakdown />)
    await userEvent.click(await screen.findByTestId('breakdown-tab-revisions'))
    await userEvent.click(screen.getByRole('button', { name: /Version 1/ }))
    expect(await screen.findByTestId('version-card')).toHaveTextContent('Version 1 · script-v1.txt')
    expect(screen.getByText(/nothing earlier to compare/)).toBeInTheDocument()
    await userEvent.click(screen.getByTestId('version-view'))
    expect(screen.getByTestId('breakdown-old-version')).toHaveTextContent('version 1, an earlier breakdown')
    expect(screen.getAllByTestId('breakdown-scene')).toHaveLength(1)
    expect(screen.queryByTestId('breakdown-upload-draft')).toBeNull()
    await userEvent.click(screen.getByTestId('breakdown-back-latest'))
    expect(screen.queryByTestId('breakdown-old-version')).toBeNull()
    expect(screen.getAllByTestId('breakdown-scene')).toHaveLength(2)
  })

  it('view-only members see the breakdown without the buttons', async () => {
    api.getBreakdown.mockResolvedValue(state({}, true))
    show(<Breakdown />, project({ role: 'editor', canEdit: false, canManage: false, isOwner: false }))
    await screen.findByTestId('breakdown-stale')
    expect(screen.queryByTestId('breakdown-analyse')).toBeNull()
    expect(screen.queryByTestId('breakdown-upload-draft')).toBeNull()
  })
})

const TEAM: TeamT = {
  ownerEmail: 'owner@studio.in',
  members: [
    { id: 'm1', email: 'writer@studio.in', role: 'writer', canEdit: true, status: 'active', invitedBy: 'owner@studio.in', createdAt: '2026-12-08T10:00:00Z' },
    { id: 'm2', email: 'dop@studio.in', role: 'cinematographer', canEdit: false, status: 'invited', invitedBy: 'owner@studio.in', createdAt: '2026-12-08T10:00:00Z' },
  ],
  me: { ...OWNER, email: 'owner@studio.in' },
  roles: { director: 'Director', producer: 'Producer', writer: 'Writer', cinematographer: 'Cinematographer', editor: 'Editor', other: 'Other' },
}

describe('Team Collaboration', () => {
  it('the owner invites people with a role and access', async () => {
    api.getTeam.mockResolvedValue(TEAM)
    api.inviteMember.mockResolvedValue({})
    show(<Team />)
    const rows = await screen.findAllByTestId('team-member')
    expect(rows).toHaveLength(2)
    expect(rows[1]).toHaveAttribute('data-status', 'invited')
    await userEvent.type(screen.getByTestId('team-email'), 'editor@studio.in')
    await userEvent.selectOptions(screen.getByTestId('team-role'), 'editor')
    await userEvent.selectOptions(screen.getByTestId('team-access'), 'view')
    await userEvent.click(screen.getByTestId('team-invite-button'))
    expect(api.inviteMember).toHaveBeenCalledWith('p1', 'editor@studio.in', 'editor', false)
    expect(await screen.findByTestId('team-notice')).toHaveTextContent('Invited editor@studio.in')
  })

  it('changes a member’s access', async () => {
    api.getTeam.mockResolvedValue(TEAM)
    api.updateMember.mockResolvedValue({})
    show(<Team />)
    await userEvent.selectOptions(await screen.findByLabelText('Access of writer@studio.in'), 'view')
    expect(api.updateMember).toHaveBeenCalledWith('p1', 'm1', { canEdit: false })
  })

  it('a writer sees the team, can’t manage it, and can leave', async () => {
    api.getTeam.mockResolvedValue({ ...TEAM, me: { role: 'writer', canEdit: true, canManage: false, isOwner: false, email: 'writer@studio.in' } })
    api.removeMember.mockResolvedValue(undefined)
    show(<Team />, project({ role: 'writer', canEdit: true, canManage: false, isOwner: false }))
    await screen.findAllByTestId('team-member')
    expect(screen.queryByTestId('team-invite')).toBeNull()
    expect(screen.getByText(/as/)).toHaveTextContent('Writer')
    await userEvent.click(screen.getByTestId('team-leave'))
    expect(api.removeMember).toHaveBeenCalledWith('p1', 'm1')
  })

  it('asks for a film first', () => {
    show(<Team />, null)
    expect(screen.getByTestId('team-empty')).toHaveTextContent('Open a film')
  })
})

describe('Projects: invitations and shared films', () => {
  it('accepts an invitation and shows the shared film with its role', async () => {
    const shared = { id: 'p9', title: 'Rain Song', genre: 'Drama', status: 'planned', logline: '', thumbnailUrl: null, assetCount: 0,
      role: 'writer', shared: true, ownerEmail: 'owner@studio.in', createdAt: '2026-12-08T10:00:00Z', updatedAt: '2026-12-08T10:00:00Z' }
    api.listProjects.mockResolvedValueOnce([]).mockResolvedValue([shared])
    api.listInvitations.mockResolvedValue([{ id: 'i1', projectId: 'p9', projectTitle: 'Rain Song', role: 'writer', canEdit: true, invitedBy: 'owner@studio.in', createdAt: '2026-12-08T10:00:00Z' }])
    api.acceptInvitation.mockResolvedValue({})
    show(<ProjectsPage />, null)
    expect(await screen.findByTestId('invitation')).toHaveTextContent('owner@studio.in invited you to “Rain Song” as Writer')
    await userEvent.click(screen.getByTestId('invitation-accept'))
    expect(api.acceptInvitation).toHaveBeenCalledWith('i1')
    expect(await screen.findByTestId('shared-badge')).toHaveTextContent('Shared · Writer')
    expect(screen.getByText('Owner: owner@studio.in')).toBeInTheDocument()
    expect(screen.queryByLabelText('Delete Rain Song')).toBeNull()
    expect(screen.queryByTestId('invitation')).toBeNull()
  })
})
