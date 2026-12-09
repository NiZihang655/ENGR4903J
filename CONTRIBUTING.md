# Contributing to ENGR4903J

## Start with the shared state

Fetch `origin main` and check the current branch, worktree and staged changes before editing. Review incoming commits and coordinate any overlap with the people editing those files. With an agreed sync and a clean worktree, update `main` using `git pull --ff-only origin main`, then create a personal branch with `git switch -c your-name/short-topic`. A divergence or overlapping edit needs coordination before integration. Preserve existing work and job outputs.

## Make and verify a focused change

Read the [repository guide](README.md) and the relevant operating or acceptance notes. Keep shared interface changes explicit, especially TCP payloads, result trace formats and device commands. Before editing a `.vi`, `.slx` or `.mat` file, agree who owns the edit and which base revision to use. Binary changes need review in the corresponding native tool and may require one member to reapply edits manually.

Run `py -3.11 tools/run_checks.py`, or use the interpreter from your virtual environment. For model and LabVIEW changes, record the product release and the native operation exercised. State whether the evidence came from an offline fixture, loopback, a physical-model run or a hardware test. Keep the accepted results and document known limits.

## Project figures

1. Follow the existing SIL report figure style for simulation results. Use a white background, a light grid, aligned time axes and consistent scales for like quantities. In before/after comparisons, draw the baseline in dashed red and the revised run in solid teal. Group related measurements into panels, label units and mark relevant events, reference limits and offline periods. Use the SIL figures as a visual reference. Use the requested experiment's own data.
2. Write all figure text in English, including titles, panel labels, axes, units, legends, annotations and figure captions. The surrounding report or discussion may use the audience's language.

## Submit for review

1. Fetch again and check for new edits to the same shared files before committing or pushing.
2. Review `git status`, `git diff` and the staged diff. Keep credentials, local environment files, AGENTS.md, personal AI prompts and incidental runtime data out of the commit. The shared environment template is the place for portable defaults.
3. Use focused commit messages such as `docs: explain Windows setup` or `fix: preserve playback file on deferred publish`.
4. Push your personal branch and open a pull request against `main`. Describe the behavior change, files affected, test evidence and any machine setup required. Ask a teammate to review before merging. For binary files, identify the source revision and explain the changes visible in the native tool.
