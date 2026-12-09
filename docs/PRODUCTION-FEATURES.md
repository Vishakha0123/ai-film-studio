# Production features

Three features under **Production** in the Director sidebar.

## AI Script Breakdown (`Breakdown`)

- **Source:** the film's own screenplay (or the full-length film's scene scripts), or an uploaded screenplay
  (PDF, Word, Fountain, text — up to 10 MB). With no film open, uploading a screenplay creates a project for it.
- The script is split at its scene headings (`INT.` / `EXT.`). The story model (Sarvam) lists per scene: cast,
  location, time, extras, props, costumes and production needs (stunts, vehicles, animals, special effects, VFX,
  makeup …). Heading, place, time and page length (in eighths) are read from the script itself.
- The film-wide lists — cast, locations, props, costumes, requirements — and totals (scenes, pages, day/night,
  rough shoot days at ~4 pages/day) are built in code, so they always add up.
- Long scripts are read in chunks of ~14,000 characters (a feature film is ~15–25 calls). It runs as a background job.
- Prompt: `backend/app/prompts/script_breakdown.v1.md` · service: `backend/app/services/breakdown.py`.

## Script Revision Intelligence (`Breakdown → Revisions`)

- Every breakdown is saved as a **version** (`script_breakdowns` table).
- When the film's screenplay changes, the Breakdown page shows **"The screenplay has changed"** → *Analyse the changes*.
  For an uploaded script, *Upload a new draft*.
- Scenes whose text didn't change keep their breakdown **without another AI call** (cheaper, and the comparison
  only shows real changes).
- The comparison lists: scenes added / removed / changed (with what changed: place, time, cast, props, needs, length),
  characters and locations affected, props / costumes / needs added or removed, production numbers before → after,
  and **budget** and **schedule** impact notes (new location → fees, permits, unit move; new cast → casting, fee,
  costume; more night scenes → night rates; shoot days change …). These are rule-based notes — there is no budget
  or schedule module yet, so no currency figures.

## Team Collaboration (`Team`)

- The owner invites people **by the email they sign in with** (Google), with a role — director, producer, writer,
  cinematographer, editor, assistant director, production manager, art director, costume, makeup, sound, music,
  VFX, actor, other — and **Can edit** or **Can view**.
- The invited person signs in → **Projects → Invitations → Accept**. The film then shows in their Projects as
  *Shared · Writer* (etc.) and opens in their Director.
- Access: owner — everything; *Can edit* — change the film, run AI, break down; *Can view* — read only (a "View only"
  badge in the Director, and the server refuses changes); directors and producers with edit access can also manage
  the team; only the owner deletes the film. Anyone can leave a film from the Team page.
- No emails are sent yet: tell the person to sign in. Sending invitation emails needs an email service (e.g. Amazon SES).
- Two people editing the same section at the same moment: the last save wins.
- Table `project_members`; access rules in `backend/app/services/access.py` (used by every project route).

## Deploying

Nothing extra: the database migration (`0005_production`) runs when the API starts. Deploy the API zip and the
website as usual (see `DEPLOYMENT-AWS.md`).
