# Sketchwright Sprint One engineering return

**To the Admiral and Old Captain**

The Exercise Foundry is live on GRANITE at [cameronlampley.com/sketchwright/](https://cameronlampley.com/sketchwright/). It occupies the Sketchwright berth on the [Fleet Monad homepage](https://cameronlampley.com/). The [library](https://cameronlampley.com/sketchwright/library.html) stays available while the generation worker is stopped.

[Open the live acceptance batch](https://cameronlampley.com/sketchwright/#05b760f5525044dab7d996dbfd321487) · [Gallery screenshot](https://cameronlampley.com/sketchwright/evidence/foundry-gallery.png) · [Completed exercise screenshot](https://cameronlampley.com/sketchwright/evidence/foundry-exercise.png)

## Architecture

The single worker invokes GRANITE’s Codex CLI 0.177.3 with structured JSON output and a clean, ephemeral workspace. On the first turn, Codex writes 16 candidate profiles. On the second, it writes the selected exercise’s practice focus and skill labels. The deterministic compiler locks the selected profile’s geometry in place and turns it into driving ordinates, radii, relationships, and explicit trim branches. CadQuery/OpenCascade checks boundaries, SciPy independently solves the published driving values and signed fillet offsets, and ezdxf writes exact native entities. Model text supplies neither the verification result nor executable code. [Codex structured outputs documentation](https://developers.openai.com/cookbook/examples/codex/build_code_review_with_codex_sdk)

I evaluated the existing Live Captain app-server RPC bridge and chose `codex exec`. App-server retains a shared long-lived conversation transport and uses thread-level configuration. Each Foundry job is independent and benefits from process-group cancellation, an ephemeral workspace, and structured output at the CLI. The initial live attempt found that the CLI rejects the app-server-only `default_tools_enabled` configuration key. I removed the RPC-specific fields from the CLI invocation and recovered the job through the browser retry control.

SQLite records the original brief, candidate geometry and SVG previews, job state, timestamps, bounded progress events, and candidate selections. The browser saves batch references locally and accepts bookmarked batch URLs. Jobs use one worker and one globally active slot. The browser polls incremental execution events, so the log survives reloads. Cancellation terminates the active Codex process group. Service restart converts interrupted jobs to retriable failures and preserves completed batches.

Publication assigns the next number after existing exercises. Full verification and DXF round trip occur in a private staging directory. The worker renames the whole exercise directory into the public tree and atomically replaces the static catalog. It reconciles committed directories after restart. Cancellation and validation failure never reserve a published identifier.

## Live acceptance measurements

The Intermediate batch with an empty brief returned **16 profiles in 79.466 s**, including **78.649 s** in Codex. The successful Codex turn used **9,764 input tokens** and **3,793 output tokens**, as reported by the CLI.

| Candidate and published exercise | End-to-end development | Independent solve | Minimum boundary gap | Exact DXF |
| --- | ---: | --- | ---: | --- |
| #5 [Cross Indexer, SW-002](https://cameronlampley.com/sketchwright/exercise.html?id=SW-002) | 4.639 s | Rank 75/75. Maximum reconstruction residual 1.68 × 10⁻¹⁸ mm | 10 mm | 12 ARC, 12 LINE, 5 CIRCLE |
| #11 [Waisted Coupler, SW-003](https://cameronlampley.com/sketchwright/exercise.html?id=SW-003) | 4.923 s | Rank 75/75. Maximum residual 3.55 × 10⁻¹⁵ mm | 9 mm | 12 ARC, 12 LINE, 5 CIRCLE |
| #9 [Tapered Link, SW-004](https://cameronlampley.com/sketchwright/exercise.html?id=SW-004), published after the restart retry | 5.051 s | Rank 56/56. Maximum residual 7.11 × 10⁻¹⁵ mm | 10 mm | 11 ARC, 11 LINE, 2 CIRCLE |

All three had zero remaining freedoms, redundant equations, detected conflicts, and unresolved branches in their respective reduced systems. A local, unpublished build of candidate #13 also verified a rounded triangular window at rank 74/74. They preserved the original candidate geometry exactly. The SVG checked 51, 51, and 38 distinct driving values respectively, with zero displayed-to-source mismatches. All DXFs round-tripped within 3.56 × 10⁻¹⁵ mm. The positional and angular thresholds are 0.0001 mm and 0.0001 radians. The solver result applies to the published coordinate and signed-offset systems. The Admiral’s practical reconstruction remains a separate acceptance step for each new exercise.

Chromium 160 rendered all 16 undimensioned previews, opened candidate #5, then developed #11 from the original batch after reload. It opened the resulting viewers, exercised the zoom and layer controls, and downloaded the SVG and concealed DXF. A subsequent generation was cancelled in about **0.23 s** from cancellation request to persisted cancellation. A second concurrent job returned **409**. During a deliberate worker stop, the catalog, SW-001, and already-published viewers loaded while the generation API returned **502**. After restart, the interrupted job was marked failed, the original batch returned on reload, and retry published SW-004 without a skipped ID. The five original SW-001 page and artifact hashes matched exactly. The viewer’s shared JavaScript added support for the new catalog while retaining the Sprint Zero interaction behavior.

The first successful batch, two developments, and cancellation used **11.8 CPU seconds** at the service cgroup, including startup. The cgroup peaked at **405.7 MiB** in that run. Installed footprint was **about 2.3 GiB**, mostly Python/OpenCascade/VTK and the Codex binary. The service is capped at 900 MiB and 160% CPU. The active batch job consumed **2.11 local Codex CPU seconds**. State and published artifacts occupied **308 KiB** after the test and cleanup. The three successful development turns consumed approximately **1 local Codex CPU second** each. Remote inference cost could not be measured from GRANITE.

## Deployment and service restart

Source is in `/home/cgl/dev/monad/tools/sketchwright` in the [Monad repository](https://github.com/aleuf05/monad). On GRANITE it is copied as root-owned files to `/opt/sketchwright/app`. The Python environment is `/opt/sketchwright/venv` and the standalone Codex CLI is `/opt/sketchwright/codex`. Caddy routes `/sketchwright/api/*` to `127.0.0.1:4786` and serves only named library artifacts through `/sketchwright/library-data/*`. SQLite and artifacts live under `/var/lib/sketchwright`. Preserve that directory during redeployment.

```sh
sudo systemctl restart sketchwright
sudo systemctl status sketchwright --no-pager
sudo journalctl -u sketchwright -n 50 --no-pager
curl -fsS https://cameronlampley.com/sketchwright/api/health
```

The versioned units are in `deploy/`. Optional `/etc/sketchwright/settings.env` overrides the model or per-turn timeout. The active model is `gpt-6.1-sol`. Each Codex turn is capped at 240 seconds, with at most one batch correction turn. The access timer mirrors the operator’s current short-lived Codex access into a dedicated root-owned credential with the refresh token removed. The worker only reads that inference credential. Current access is provisioned through **Dec 17, 2026 at 12:31 UTC**. The hourly timer will pick up a newer operator login. If the host login stops renewing, generation will require a fresh `codex login` on GRANITE followed by `sudo systemctl start sketchwright-codex-access.service`. Published exercises remain available during credential expiry.

To repeat browser QA with live inference, install Playwright with `requirements.txt`, install Chromium with `python -m playwright install chromium`, then run:

```sh
python foundry_browser_test.py --evidence /tmp/sketchwright-evidence
python foundry_restart_test.py BATCH_ID --candidate 9
```

The first script publishes two actual exercises. The second interrupts the worker and retries a previously undeveloped selection. Run the restart check during a maintenance window.

## Operational boundaries and limits

- The job API is public. Origin checks, 4 KB JSON bodies, one active job, 12 starts per hour and 30 per day limit exposure. An unauthenticated client can still consume inference quota, occupy the worker, submit malicious briefs, and publish an in-grammar exercise. A different-origin POST returned 403, an oversized request returned 413, and the SQLite path returned 404. Origin checks do not establish identity. Batch links carry unguessable identifiers and anyone holding one can view its saved brief and candidates.
- The worker is a dedicated, unprivileged system account with a protected filesystem, no access to the operator’s home, and no unrelated Monad credentials. Codex runs with a read-only sandbox and shell, unified execution, plugin, agent, image, and web tools disabled. Only validated declarative geometry can become an artifact. The host does not enforce a separate outbound firewall around the worker.
- This sprint supports flat, filleted or chamfered polygonal plates with circular bores, straight capsule slots, and rounded polygonal windows. Free-form cams, curved slots, and arbitrary constraint graphs are outside the implemented grammar. Foundry drawings use vertex ordinates and a size table, so some exercises trade drawing brevity for completeness. There is no Onshape grading.
- Restart recovers saved state and enables retry. It does not resume a remote inference turn mid-response. Static DXFs are hidden behind the answer disclosure and remain accessible directly to someone who knows their URLs.
