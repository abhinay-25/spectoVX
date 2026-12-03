# Start here (for you, the human)

## 1. One-time setup (15 min)
Install, then check each in a new terminal:
- git, Python 3.11, Node 20+, Docker Desktop (optional but recommended)
- uv: see https://docs.astral.sh/uv/ for the install command for your OS
- pnpm: `npm install -g pnpm`
- Claude Code (Windows PowerShell): `irm https://claude.ai/install.ps1 | iex`
  (macOS/Linux/WSL: `curl -fsSL https://claude.ai/install.sh | bash`). Then `claude --version`.
- Windows: install Git for Windows so Claude Code can use bash.

## 2. Put this folder in place
```
unzip causaltwin-kit.zip -d causaltwin
cd causaltwin
git init
git add -A && git commit -m "Kit: rules, tasks, docs"
```
Create an empty GitHub repo and push (`git remote add origin ... && git push -u origin main`).

## 3. How every task runs
```
cd causaltwin
claude
```
Type:
> Read CLAUDE.md, PROGRESS.md and DECISIONS.md, then do tasks/T00-scaffold.md. Plan first, then build.

- For big tasks (T02, T04, T05, T07, T08, T11, T13) press **Shift+Tab** to switch to plan mode first, read the
  plan, push back if it skips something in the task's acceptance checks, then let it build.
- When it finishes: check that the acceptance checks really ran (look at the output, not just its summary),
  that PROGRESS.md is updated, and that it committed.
- Then run `/clear` and start the next task with the same one-line prompt and the next file name.
  Fresh context per task = better quality and no limit problems.
- If a session runs out mid-task, open a new one and type:
  > Read CLAUDE.md and PROGRESS.md. Continue the half-done task from the "Last session" block.

## 4. Two sessions in parallel (saves about a day)
After T03 is done, open a second terminal in the same folder:
- Terminal A (engine): T04 → T05 → T06 → T07 → T08 → T09
- Terminal B (web): T10 → T11 → T12 → T13 (works against fixtures, no backend needed)
Both edit different folders, so they won't collide. Commit often. Never run two sessions on the same task.

## 5. Your job as the lead (Claude Code builds, you judge)
- Push back. Ask "show me the test output", "what happens if X is missing?", "is this number real?"
- Look at every screenshot it saves. If the UI looks generic, say exactly what looks generic.
- Answer items in NEEDS_FROM_HUMAN.md quickly — they block tasks.
- Watch the clock against the schedule in PROGRESS.md. If a task overruns by 50%, cut scope using the cut order.
