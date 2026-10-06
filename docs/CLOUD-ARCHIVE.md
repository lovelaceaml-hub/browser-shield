# Cloud emergency archive (GitHub Actions)

Status: built 2026-10-05 (lane X6), not yet live. Plan source: Phase 2 spec P2-F section 3.

The daily watv.org archive (truth and faith-life) moves from the Mac LaunchAgent
`com.anthony.browser-shield.watv-emergency-archive` to GitHub Actions. Same code
(`tools/emergency_archive.py`), same politeness rules (robots.txt, 2 s host delay
plus jitter, retries), different writer.

```
.github/workflows/archive-watv.yml   cron 25 8 * * * (01:25 PDT) + workflow_dispatch
  1. checkout main, then branch archive-state (state.sql.gz, drive-index.json)
  2. restore SQLite from the dump (tools/archive_state.py)
  3. emergency_archive.py --writer drive-api  (tools/drive_writer.py)
  4. dump SQLite, commit to archive-state; job summary = counts
.github/workflows/refresh-docx.yml   dispatch only: rebuild DOCX from Drive Markdown
        |
        v  Drive API v3, scope drive.file, md5 verified, appProperties url + sha256
My Drive/Browser Shield (cloud)/<slug>/*.md, *.docx   (app-created; drag under Automation)
My Drive/Automation/Browser Shield/                   (Mac-era archive, frozen, untouched)
```

## Pieces

| File | Role |
|---|---|
| `tools/drive_writer.py` | `DriveWriter`: same interface as `apps/helper-daemon/paths.py` (`output_root`, `write_via_temp`, `write_text`) plus `artifact_exists`, `materialize_site`, `remove` (Drive Trash, never hard delete), `copy_file`. `DriveIndex` lists the app folder. CLI: `whoami`, `index`. |
| `tools/emergency_archive.py` | `--writer local|drive-api`, `--drive-mirror`, `--drive-index`; paths stored relative to the writer root; `reset_missing_done` asks the writer; `runs.report_json` no longer stores the per-file `outputs` list (`--compact-runs` strips it from old rows); ops beats. |
| `tools/archive_state.py` | `restore`, `dump` (refuses to shrink state), `summary`, `seed-from-index` (rebuild state from Drive if the branch is lost). |
| `tools/archive_parity.py` | Daily Mac vs cloud parity check during the parallel week. |
| `ops/cloud-archive/state.sh` | Fetch and push the orphan branch `archive-state`. |
| `tools/requirements-cloud.txt` | Pinned Python packages for the runner. |

## Configuration

Repository secrets (Settings, Secrets and variables, Actions):

- `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`: the same Desktop OAuth client and token used by church-data-backup (scope `drive.file`, app "In production" so the token does not expire after 7 days).
- `OPS_BEAT_URL`, `OPS_TOKEN_CLOUD`: optional; without them the beat step logs one line and skips.

Repository variables:

- `ARCHIVE_CLOUD_ENABLED`: `true` turns on the daily schedule. Leave unset until both seeds are done.
- `BROWSER_SHIELD_DRIVE_FOLDER_ID`: optional pin for the app folder id (printed by the `Drive check` step). Without it the job finds the folder by name plus an app marker.

## Modes (workflow_dispatch input `mode`)

| Mode | What it does | Saves state |
|---|---|---|
| `probe` | Drive check (creates the folder on first run) plus discovery of both sections from the runner's IP. Pass: `entry_points_succeeded > 0` and no 403/429 in the log. | no |
| `discover` | Discovery only, queue saved. | yes |
| `seed-truth`, `seed-faith-life` | First full crawl of one section (about 1 to 1.5 hours each). Use `limit` to split; re-run to resume. | yes, even on timeout |
| `daily` | Both sections; what the schedule runs. Refuses to run before a seed exists. | yes |

## Monitoring

- Heartbeat job name for the daily run is unchanged: `browser-shield-watv-emergency-archive`, host `gha`.
- Probe, discover and seed runs send no beats.
- The job summary lists counts per site, the last successful run per site and failed runs in the last 7 days. GitHub emails the owner when a run fails.

## Parallel week and cutover

1. Daily on both sides for up to 7 days. On the Mac, run `tools/archive_parity.py` (usage in its header) against a copy of the Mac DB and the cloud dump. All five checks must pass every day.
2. Cutover: boot out the three Mac agents and keep their plists for rollback. Rollback is `launchctl bootstrap` of the saved plists; the Mac DB and folder were never touched by the cloud job.

## Recovery

- Bad run: `git revert` its commit on `archive-state`.
- Lost branch: run `python tools/drive_writer.py index --out drive-index.json`, then `python tools/archive_state.py seed-from-index --index drive-index.json --db archive.sqlite3`, then `dump` it into a new `archive-state` commit.
- History size: about 0.3 MB per daily commit. Squash the branch yearly (one commit holding the latest state).
