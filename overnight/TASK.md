# TASK (night 4)
Work ONLY in /root/geofactory-ai-documentary on branch overnight/v2. Do not switch branches. Do not push. No web search, no network, no downloads, no pip install, no secrets, no Piper. Disk is almost full: no big files, no repo copies.

RULES
- Never git add -A. Add exact files only. Run git status --short before every commit.
- Never commit CHANGELOG.md, NEXT_TASK.md, PROJECT_STATUS.md, anything in overnight/, recovery files or zips.
- Every claim needs raw command output. Not executed = NOT RUN. Inference = INFERENCE. skip is not pass.
- Never weaken a test, invariant, limit (min 1.0 s, max 6.0 s) or gate. Label each change CODE FIX or TEST FIX. A TEST FIX needs a minimal failing input as proof the test is wrong.
- Full suite command: timeout 900 python3 -m unittest discover -v (night 3 took about 35 s). Commit only with 0 failures and 0 errors.
- BLOCKED is allowed only after 3 real attempts, each with: the printed failing input WITH its word timings, the hypothesis, the code change, and the raw result. Without those, do not write BLOCKED, keep working.
- Do NOT write FINAL_REPORT.md or overnight/DONE until M1 to M5 are each COMMITTED or properly BLOCKED.
- One task per round. After each task update the first line (STATUS:) of overnight/PROGRESS.md.

M1 - subtitles (geofactory/subtitles/generator.py, tests/test_subtitles.py)
Current failures: cue below 1.0 s, cue above 6.0 s (seeded invariant and fixed seed 42 cases). Step 1: print build_cues, then print the failing inputs as (word, start, end) lists plus the produced cues. Step 2: decide with evidence whether a valid partition exists for each failing input (all cues between 1.0 and 6.0 s, split only at word boundaries). Step 3: CODE FIX by replacing greedy packing with a dynamic-programming partition over word boundaries that minimises violations, prefers breaks at punctuation, and keeps cues balanced. Cue duration means last word end minus first word start. Only when a cue is still under 1.0 s because the whole text is shorter or a pause makes it unavoidable, you may extend that cue's END, never beyond the next cue's start and never earlier than the word timing, and never extend the START. If an input is truly infeasible (for example a single word longer than 6.0 s, or total speech shorter than 1.0 s with no neighbour), document it, make validate_srt behaviour for that case explicit in a test, and do NOT loosen the 1.0 and 6.0 limits for normal inputs. Add regression tests with the failing inputs as fixed cases. Commit subtitles files and tests.

M2 - fuzz (tests/test_fuzz_invariants.py)
After M1 rerun it. If it still fails, print seed, case, text, timings, cues and find the root cause. Tests stay seeded, deterministic, no network, under 30 s. Commit.

M3 - remotion_props (geofactory/timeline/remotion_props.py, tests/test_remotion_props.py, geofactory/timeline/__init__.py)
Only with a green full suite. Print git diff of geofactory/timeline/__init__.py and confirm it only adds the remotion_props export. Commit those 3 files.

M4 - pipeline glue test, offline
Write tests/test_tts_to_subtitles_e2e.py: take a short script text, run it through geofactory/tts/chunker.py, the silent TTS adapter (geofactory/tts, no network) to get word timings, then geofactory/subtitles to build an SRT, then validate_srt and the timeline module. Assert the SRT end time is within 0.5 s of the audio/timing end. If an adapter lacks word timings, report that exactly (file:line), do not fake timings. Commit.

M5 - CI gate check
Run the same pyflakes gate as .github/workflows/ci.yml (read the workflow for the exact command; if pyflakes is not installed say NOT RUN). Report any "undefined name" in files on this branch. Fix only real undefined names (CODE FIX), commit separately.

M6 - merge dry-run, READ-ONLY
No network, so origin/feature/documentary-planner may be stale: print git log --oneline -3 for it and say so. Run git merge-tree --write-tree HEAD origin/feature/documentary-planner. List conflicts. Append the result to overnight/MERGE_PLAN.md. Do NOT merge, checkout or commit.

M7 - FINAL
Write overnight/FINAL_REPORT.md: per task the commit hash, raw Ran/OK lines, BLOCKED reasons with the evidence, and a mandatory NOT RUN / UNPROVEN section. Then create overnight/DONE.
END OF TASK
