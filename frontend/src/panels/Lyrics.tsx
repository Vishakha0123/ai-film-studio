import ScriptDownload from '../components/ScriptDownload'
import SectionLanguage from '../components/SectionLanguage'
import { useEffect, useState } from 'react'
import { Elapsed } from '../lib/useElapsed'
import { DEMO_MODE, assertCompleted, editProject, waitForJob, analyzeSongs, type EditAction } from '../api'
import { useFilm, useStudio } from '../studio'
import type { Lyrics as LyricsData, SongAnalysisResult, SongRecommendation } from '../types'
import MoreSongs from '../components/MoreSongs'
import { useFilmEdit } from '../lib/useFilmEdit'
import DirectAI from '../components/DirectAI'
import LanguageFix from '../components/LanguageFix'

const SECTIONS = ['Verse', 'Pre-Chorus', 'Chorus', 'Bridge'] as const
type Section = typeof SECTIONS[number]

/** What each AI action asks the story model to do to the song (it keeps the film's language). */
const ACTIONS: Record<string, { action: EditAction; instruction: string }> = {
  'Complete Lyrics': { action: 'continue', instruction: 'Complete the song: make sure the verse, pre-chorus, chorus and bridge are all full and finished.' },
  'Improve Rhyme': { action: 'improve', instruction: 'Improve the rhyme and rhythm of the song while keeping its meaning.' },
  'Increase Emotion': { action: 'improve', instruction: 'Make the song more emotional and moving.' },
  'Add Verse': { action: 'continue', instruction: 'Add a second verse after the first one (in the "verse" section, separated by a blank line).' },
  'Generate Chorus': { action: 'transform', instruction: 'Write a new, more memorable chorus. Keep the other sections.' },
  Regenerate: { action: 'transform', instruction: "Write a completely new theme song for this film." },
}

const toContent = (l?: LyricsData): Record<Section, string> =>
  ({ Verse: l?.verse ?? '', 'Pre-Chorus': l?.preChorus ?? '', Chorus: l?.chorus ?? '', Bridge: l?.bridge ?? '' })

/* ---------- Song Recommendation Card ---------- */

function SongCard({ song, index, onGenerate, onDelete, generating, generated }: {
  song: SongRecommendation; index: number; onGenerate: () => void; onDelete: () => void; generating: boolean; generated: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  return (
    <div className="px-5 sm:px-6 py-5 rounded-xl" style={{ backgroundColor: '#111113', border: '1px solid rgba(255,255,255,0.06)' }} data-testid={`song-card-${index}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold px-2 py-0.5 rounded-full" style={{ backgroundColor: 'rgba(212,168,75,0.15)', color: '#d4a84b' }}>
              Song {index + 1}
            </span>
            {generated && <span className="text-xs px-2 py-0.5 rounded-full bg-green-900/30 text-green-400">Generated</span>}
          </div>
          <p className="text-sm font-semibold text-zinc-200 mt-2">{song.title}</p>
          <p className="text-xs text-zinc-500 mt-1">{song.mood} · {song.style}</p>
        </div>
        <button onClick={() => setExpanded(!expanded)} className="text-xs text-zinc-500 hover:text-zinc-300 mt-1 shrink-0">
          {expanded ? 'Less ▴' : 'More ▾'}
        </button>
      </div>

      <p className="text-xs text-zinc-400 mt-3">{song.purpose}</p>

      {expanded && (
        <div className="mt-4 space-y-3 pt-3" style={{ borderTop: '1px solid rgba(255,255,255,0.05)' }}>
          <div>
            <p className="text-[10px] text-zinc-600 uppercase tracking-widest mb-1">Scene / Moment</p>
            <p className="text-xs text-zinc-400">{song.sceneDescription || song.moment}</p>
          </div>
          {song.singer && (
            <div>
              <p className="text-[10px] text-zinc-600 uppercase tracking-widest mb-1">Suggested Singer</p>
              <p className="text-xs text-zinc-400">{song.singer}</p>
            </div>
          )}
        </div>
      )}

      <div className="flex items-center gap-2 mt-4 pt-3" style={{ borderTop: '1px solid rgba(255,255,255,0.05)' }}>
        {!generated && (
          <button
            onClick={onGenerate}
            disabled={generating}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-50"
            style={{ backgroundColor: '#d4a84b', color: '#09090b' }}
          >
            {generating ? 'Generating…' : 'Generate Lyrics'}
          </button>
        )}
        <button onClick={onDelete} className="px-3 py-1.5 rounded-lg text-xs font-medium text-zinc-500 hover:text-red-400 border border-transparent hover:border-red-900/30">
          Remove
        </button>
      </div>
    </div>
  )
}

/* ---------- Main Panel ---------- */

export default function Lyrics() {
  const film = useFilm()
  const { project, refreshProject } = useStudio()
  const song = film.lyrics
  const [activeSection, setActiveSection] = useState<Section>('Verse')
  const [activeAction, setActiveAction] = useState<string | null>(null)
  const [content, setContent] = useState<Record<Section, string>>(() => toContent(song))
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Song analysis state
  const [analysis, setAnalysis] = useState<SongAnalysisResult | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [generatingSong, setGeneratingSong] = useState<number | null>(null)
  const [generatedSongs, setGeneratedSongs] = useState<Set<number>>(new Set())

  const edit = useFilmEdit()
  const original = toContent(song)
  const changed = SECTIONS.some(sec => content[sec] !== original[sec])
  const saveLyrics = () => edit.save('Saving your lyrics…', {
    lyrics: { ...(song ?? { title: '', style: '' }), verse: content.Verse, preChorus: content['Pre-Chorus'], chorus: content.Chorus, bridge: content.Bridge },
  })

  // A new song from the AI (plan, edit, another language) replaces what's on screen.
  useEffect(() => setContent(toContent(song)), [song])

  const run = async (name: string, req: { action: EditAction; instruction: string }) => {
    setActiveAction(name)
    setError(null)
    if (DEMO_MODE || !project) return
    setWorking(true)
    try {
      assertCompleted(await waitForJob(await editProject(project.id, req.action, 'lyrics', req.instruction)))
      await refreshProject()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The song could not be updated.')
    } finally {
      setWorking(false)
    }
  }

  const handleAnalyzeSongs = async () => {
    if (!project) return
    setAnalyzing(true)
    setError(null)
    try {
      const result = await analyzeSongs(project.id)
      setAnalysis(result)
      setGeneratedSongs(new Set())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not analyze songs.')
    } finally {
      setAnalyzing(false)
    }
  }

  const handleGenerateSong = async (songRec: SongRecommendation, index: number) => {
    if (!project) return
    setGeneratingSong(index)
    setError(null)
    try {
      const instruction = `Write a new song called "${songRec.title}" for this film. Purpose: ${songRec.purpose}. Mood: ${songRec.mood}. Style: ${songRec.style}. It plays during: ${songRec.sceneDescription || songRec.moment}. ${songRec.singer ? `Sung by ${songRec.singer}.` : ''}`
      assertCompleted(await waitForJob(await editProject(project.id, 'continue', 'songs', instruction)))
      await refreshProject()
      setGeneratedSongs(prev => new Set([...prev, index]))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not generate song lyrics.')
    } finally {
      setGeneratingSong(null)
    }
  }

  const handleRemoveSongRec = (index: number) => {
    if (!analysis) return
    const updated = { ...analysis, songs: analysis.songs.filter((_, i) => i !== index), totalSongs: analysis.totalSongs - 1 }
    setAnalysis(updated.songs.length ? updated : null)
  }

  return (
    <div className="h-full overflow-y-auto px-4 sm:px-6 py-8" data-testid="panel-lyrics">
      <div className="max-w-2xl mx-auto space-y-6 animate-fade-up">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold tracking-widest uppercase mb-2" style={{ color: '#d4a84b' }}>Lyrics Studio</p>
            <h2 className="text-3xl font-light mb-1" style={{ fontFamily: 'Fraunces, Georgia, serif', color: '#f4f0ea' }} data-testid="song-title">
              {song?.title || 'Theme song'}
            </h2>
            <p className="text-sm text-zinc-500">{song?.moment || 'Main theme'} · {film.title}{song?.style ? ` · ${song.style}` : ''}</p>
          </div>
          {song && <SectionLanguage target="lyrics" what="song" />}
        </div>

        {project && film.only === 'lyrics' && song && <ScriptDownload projectId={project.id} part="lyrics" />}

        {/* AI Song Analysis — Analyze Screenplay for Song Recommendations */}
        {project && !DEMO_MODE && (
          <div className="px-5 sm:px-6 py-5 rounded-xl" style={{ backgroundColor: 'rgba(212,168,75,0.04)', border: '1px solid rgba(212,168,75,0.12)' }}>
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-xs font-semibold" style={{ color: '#d4a84b' }}>AI Song Recommendations</p>
                <p className="text-xs text-zinc-500 mt-0.5">Analyze screenplay to suggest how many songs and what kind</p>
              </div>
              <button
                onClick={handleAnalyzeSongs}
                disabled={analyzing}
                className="px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-50 shrink-0"
                style={{ backgroundColor: '#d4a84b', color: '#09090b' }}
              >
                {analyzing ? <><Elapsed active className="mr-1 opacity-60" />Analyzing…</> : analysis ? 'Re-analyze' : 'Analyze Screenplay'}
              </button>
            </div>
          </div>
        )}

        {/* Song Recommendations */}
        {analysis && (
          <div className="space-y-4" data-testid="song-recommendations">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs font-semibold tracking-widest uppercase" style={{ color: '#d4a84b' }}>
                  Recommended: {analysis.totalSongs} songs
                </p>
                <p className="text-xs text-zinc-500 mt-1">{analysis.reasoning}</p>
              </div>
            </div>
            {analysis.songs.map((s, i) => (
              <SongCard
                key={`${s.title}-${i}`}
                song={s}
                index={i}
                onGenerate={() => handleGenerateSong(s, i)}
                onDelete={() => handleRemoveSongRec(i)}
                generating={generatingSong === i}
                generated={generatedSongs.has(i)}
              />
            ))}
          </div>
        )}

        {!song ? (
          <div className="px-6 py-10 rounded-xl text-center" style={{ backgroundColor: '#111113', border: '1px dashed rgba(255,255,255,0.08)' }} data-testid="no-song">
            <p className="text-sm text-zinc-400 mb-1">This film doesn't have a song yet.</p>
            <p className="text-xs text-zinc-600 mb-5">Films made before songs were written automatically need one written now — in the film's language.</p>
            <button
              onClick={() => run('Write the song', { action: 'transform', instruction: 'Write the theme song for this film.' })}
              disabled={working || DEMO_MODE || !project}
              className="px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: '#d4a84b', color: '#09090b' }}
            >
              {working ? 'Writing the song…' : 'Write the song'}
            </button>
          </div>
        ) : (
          <>
            <LanguageFix target="lyrics" text={SECTIONS.map(sec => original[sec]).join('\n')} what="song" />
            {/* Section tabs */}
            <div role="tablist" className="flex gap-1 p-1 rounded-xl" style={{ backgroundColor: '#111113', border: '1px solid rgba(255,255,255,0.06)' }}>
              {SECTIONS.map(s => (
                <button
                  key={s}
                  role="tab"
                  aria-selected={activeSection === s}
                  onClick={() => setActiveSection(s)}
                  className="flex-1 py-2 rounded-lg text-xs font-medium transition-all"
                  style={{
                    backgroundColor: activeSection === s ? 'rgba(255,255,255,0.07)' : 'transparent',
                    color: activeSection === s ? '#f4f0ea' : '#71717a',
                  }}
                >
                  {s}
                </button>
              ))}
            </div>

            {/* Lyrics editor */}
            <div className="px-5 sm:px-6 py-6 rounded-xl" style={{ backgroundColor: '#111113', border: '1px solid rgba(255,255,255,0.06)' }}>
              <p className="text-[10px] font-semibold tracking-widest uppercase mb-4" style={{ color: '#52525b' }}>{activeSection}</p>
              <textarea
                aria-label={`${activeSection} lyrics`}
                value={content[activeSection]}
                onChange={e => setContent(c => ({ ...c, [activeSection]: e.target.value }))}
                rows={6}
                className="w-full bg-transparent text-sm leading-loose resize-none focus:outline-none"
                style={{ color: '#d4d4d8', fontFamily: 'Fraunces, Georgia, serif', fontSize: '15px', lineHeight: '2' }}
              />
              {changed && (
                <div className="flex flex-wrap items-center gap-2 pt-3 border-t" style={{ borderColor: 'rgba(255,255,255,0.05)' }} data-testid="lyrics-unsaved">
                  <span className="text-xs text-zinc-500 mr-auto">You have unsaved changes</span>
                  <button type="button" onClick={() => setContent(original)} className="px-3 py-1.5 rounded-lg text-xs font-medium text-zinc-400 hover:text-zinc-200">Undo</button>
                  <button type="button" onClick={() => void saveLyrics()} disabled={!!edit.working} className="px-4 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-60" style={{ backgroundColor: '#d4a84b', color: '#09090b' }}>
                    {edit.working ? 'Saving…' : 'Save lyrics'}
                  </button>
                </div>
              )}
              {edit.error && <p role="alert" className="mt-2 text-xs text-red-300">{edit.error}</p>}
            </div>

            {/* Full lyrics preview */}
            <div className="px-5 sm:px-6 py-6 rounded-xl" style={{ backgroundColor: 'rgba(212,168,75,0.04)', border: '1px solid rgba(212,168,75,0.12)' }}>
              <p className="text-[10px] font-semibold tracking-widest uppercase mb-4" style={{ color: '#d4a84b' }}>Full Song</p>
              {SECTIONS.map(section => (
                <div key={section} className="mb-5">
                  <p className="text-[10px] text-zinc-600 mb-1 uppercase tracking-widest">{section}</p>
                  <p className="text-sm leading-loose italic" style={{ color: '#9ca3af', fontFamily: 'Fraunces, Georgia, serif', whiteSpace: 'pre-wrap' }}>
                    {content[section]}
                  </p>
                </div>
              ))}
            </div>

            {/* AI Actions */}
            <div>
              <p className="text-xs text-zinc-600 mb-3">AI Actions</p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(ACTIONS).map(([name, req]) => (
                  <button
                    key={name}
                    onClick={() => run(name, req)}
                    disabled={working}
                    className="px-3 py-2 rounded-lg text-xs font-medium border transition-all disabled:opacity-50"
                    style={
                      activeAction === name
                        ? { backgroundColor: 'rgba(212,168,75,0.1)', borderColor: 'rgba(212,168,75,0.3)', color: '#d4a84b' }
                        : { backgroundColor: 'transparent', borderColor: 'rgba(255,255,255,0.08)', color: '#71717a' }
                    }
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>

            <DirectAI
              target="lyrics"
              appliesTo={`changes the song (you're on the ${activeSection.toLowerCase()})`}
              suggestions={['Make it a love song', 'Simpler words for kids', 'More rhymes in the chorus', 'Mention the rain']}
              placeholder={`Try "Rewrite the ${activeSection.toLowerCase()} to sound more hopeful"`}
              context={`(The creator is looking at the ${activeSection} section.)`}
            />
          </>
        )}
        <MoreSongs songs={film.songs} />
        {working && song && <p className="text-xs" style={{ color: '#d4a84b' }} data-testid="lyrics-working">Rewriting the song… <Elapsed active className="ml-1 opacity-60" /></p>}
        {error && <p role="alert" className="text-xs text-red-300">{error}</p>}
      </div>
    </div>
  )
}
