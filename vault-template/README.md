# Tempus vault

This vault is Tempus's human-readable memory and its backup. `tempus down` commits it to git.

## Who owns what

| Path | Owner | What happens |
|---|---|---|
| `Inbox/*.md` | **you** | Drop a plan, idea or pasted AI summary here. Within 15 minutes it becomes a *pending strategy*. Run `tempus plan --id N` to negotiate it. Each note is read once. |
| `Goals/<goal>/Journal/YYYY-MM-DD.md` | **you** | Fill *What I did today* and *Thinking of adding next*. The nightly review reads them and plans tomorrow's practice. Tempus creates the day's file once, from `Templates/Journal.md`, and never edits it afterwards. |
| `Goals/<goal>/<goal>.md` | shared | Tempus rewrites **only** the block between `TEMPUS:BEGIN` and `TEMPUS:END` (odds, plateau signals). Write anything you like outside it. |
| `Plans/YYYY-MM-DD.md` | Tempus | Daily note: schedule with a *why* per block, pauses, sessions, journals, decisions. |
| `Tasks/<title> (T<id>).md` | Tempus | One note per task: tier, status, goal, decision, sessions, pauses. Renamed with the task. |
| `Decisions/D-NNNN <title>.md` | Tempus | Each negotiation: options, trade-offs, what you chose, tasks it created. |
| `Friction/<reason>.md` | Tempus | Recurring pause patterns (Sleepy, Lost focus, ...): when they hit, which goals/tasks. |
| `Memory/<Kind>/<name>.md` | Tempus | Bi-temporal facts: what was true when, and what replaced it. |
| `Research/` | **you** | Phase 1b. Your notes; Tempus will only read them. |

In every Tempus note only the `TEMPUS:BEGIN … END` region and Tempus's own properties are
rewritten; notes you add below the region and properties you add yourself are kept.
Run `tempus graph` once to colour the node types in Graph View.

Rule of thumb: if you want to change the plan, add a task or a note in `Inbox/`. Don't edit `Plans/`.
