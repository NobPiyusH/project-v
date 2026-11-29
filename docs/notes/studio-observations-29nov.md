# Studio observations from real runs, 29 Nov 2026

What the logs (`E:\project-data\logs`: studio.log, studio-worker.log, media-worker.log) and today's runs showed, and what to improve.
Written while running the Earth-rings proof, the motion A/B and the real-life motion test through the studio. Newest at the bottom.

## Fixed today

| # | What happened | Fix |
|---|---|---|
| 1 | A shot with a reference picture (the Blender ring) would have failed: pod keyframes (FLUX) cannot take references. | That shot goes to Gemini alone; no pod rented for it (e89e36d). |
| 2 | Clip prompts named the wrong actor ("Sunlight") and carried picture-editing text; camera picked at random (drift right). | Plans give each beat its own `motionPrompt` and camera preset (84a5a28). |
| 3 | Wan repaints the sky every frame, so the ring smeared. | Sky replacement tool: Blender plate over the clip's sky, following the clip's push-in (84a5a28). |
| 4 | Subjects barely move (fast 2+2 graph, CFG 1, LightX2V 1.0). | Staged-sampler switch per beat; V1 made the dog splash (8c20a93). |
| 5 | The watchdog's budget stop killed the pod mid-clip (about Rs 12-15 lost). | Soft stop before a clip that would not fit; hard stop only past a Rs 20 cushion (d475f1f). |
| 6 | Clip time estimates were low (220 s per clip assumed on a 4090; the A6000 takes 340 s, V1 about 2.3x). | Measured figure + staged-sampler factor in the estimate (d475f1f). |

## To improve (not done yet)

| # | Seen in | Problem | Suggested fix | Size |
|---|---|---|---|---|
| A | power log 08:18 | The laptop went to sleep 6 min into a GPU batch; the pod self-stopped (safe, Rs 6 lost, no clips). The app keeps the laptop awake only while a Claude turn runs. | While a GPU stage runs, the studio asks Windows to stay awake (`SetThreadExecutionState` in the control-plane worker), and the status page shows a red "laptop may sleep" warning when on battery. | small |
| B | KEYFRAMES hold, 15:36 | The hold quoted Rs 48 and let the owner approve, then the rental failed on the RunPod monthly cap ($11.82 of $12). The cap was known before the question. | Check the provider's monthly cap (and the daily cap) when building the hold estimate; say "RunPod monthly cap reached: $11.82 of $12, resets 1 Dec" instead of asking. | small |
| C | KEYFRAMES failure text | "NoGpuAvailableError ... wallet: $0.18 left of the $12.00 cap" does not say the cap is monthly or who set it. | Plain words: "This month's RunPod limit ($12, set by you on 22 Nov) is used up". | tiny |
| D | KEYFRAMES hold | "2 pictures ... about Rs 48": the figure is the whole one-pod session (pictures + clips), which reads like Rs 24 a picture. | Split the line: pictures Rs x now, clips Rs y in the same rental (asked again at the clip step). | small |
| E | studio-worker.log 09:18, 15:17 | `terminate ... failed: 404 Not Found` after the pod had already stopped itself: logged as a WARNING and "the watchdog will" retry. | Treat 404 on terminate as "already gone" (INFO), close the lease. | tiny |
| F | DRAFT_GEN, motion A/B | Proof-shot rule rents a pod for 1 clip, releases it, then rents again for the batch: two start-ups (about 6 min each). | Keep the pod for the hold window while the owner looks at the proof clip (one_pod hold), or skip the proof shot for bench videos. | medium |
| G | Inspector on A/B videos | Story/continuity review marks bench reels "FAIL" (unrelated subjects by design) and costs Rs 2. | A plan flag `bench: true` skips the story review and the creative review. | tiny |
| H | RunPod balance vs ledger | Batch of 29 Nov 15:17 matched ($0.48 vs Rs 46.45). Earlier today the balance fell about $0.35 more than the ledger shows. | Nightly check: RunPod billing API vs `cost_entry` for runpod; flag a gap over $0.10 on the status page. | small |
| I | studio.log 14:31 | Watchdog could not list pods while the network was down (laptop waking). Correct behaviour, but silent on the status page. | Show "watchdog blind since hh:mm" on the What's wrong panel. | tiny |
| J | start_studio.ps1 | The dashboard (5173) is not started after a reboot. | Start `npm --prefix dashboard run dev` in the script. | tiny |
| K | gpu_pod_lease | Two old unreleased leases (projectv-motionblock, projectv-salad-*) from earlier days still show as open. | Close leases whose pod no longer exists (watchdog sweep). | tiny |
| L | test suite | Tests write `zz_test_*` rows into the real database. | Point the suite at a scratch database. | medium |
| M | motion test | "Looking up" from behind is not visible in any setting. | Planner rule: an action on the face or head needs a side or front view. | tiny |
| N | studio-worker.log 15:3x | A refused GPU rental (monthly cap) was retried 10 times (control.keyframe_request attempts 1-10) before the stage failed: slow, noisy logs. | Make NoGpuAvailableError a non-retryable Temporal error, so a cap refusal fails at once with its plain reason. | tiny |
