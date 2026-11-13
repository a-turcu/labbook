---
name: labbook-story
description: Write or refresh the story of the project from its lab notebook (docs/experiments/STORY.md) - the starting goal, how it changed, the experiments that changed it and the key discoveries. Use when the user asks for an overview or summary of all the experiments, how the project got where it is, a recap to remember the big picture, or material to present the work to people who have not seen the repo.
---

`EXP` means `python3 <this skill's directory>/scripts/exp.py`, run from inside the project's git repo.

The story is for two readers: the scientist, who wants the big picture back, and a newcomer who has never seen the repo. Write plain prose a newcomer can follow, cite an experiment id for every claim, and carry the key numbers from headlines and conclusions.

1. **Notebook.** If `docs/experiments/` is missing, there is no story to tell: say so and suggest `labbook-open` or `labbook-backfill`. Done when the notebook exists or the user has been told.
2. **Gather.** Run `EXP story --recurse`. It prints, when `STORY.md` exists, a "Since last story" block (experiments new since it was written, closed since, or removed), then the `covers:` and `open:` lines for the new front matter, then every experiment oldest first with its verdict, headline, decision, hypothesis, links and conclusion. Read the project README (and the top of `AGENTS.md`) for the original goal, and read the full files of experiments that turn the direction: those with several `led_to`, a `supersedes`, a `decision`, or a refuted verdict that ended a line of work. Done when you can say what the project set out to do and why each change of direction happened.
3. **Write.** Write `docs/experiments/STORY.md`:

   ```markdown
   ---
   updated: YYYY-MM-DD
   covers: [<copied from the digest>]
   open: [<copied from the digest>]
   ---

   # <Project>: the story so far

   ## In short
   ## Starting point
   ## Chapters
   ## Key discoveries
   ## Dead ends
   ## Where we are now
   ## Experiment map
   ```

   - **In short**: 3-5 sentences for a newcomer: the goal, how it changed, where things stand.
   - **Starting point**: the original goal or question, from the README and the earliest experiments.
   - **Chapters**: 3-6 phases as `### <name>` subsections, each saying the question at the time, the experiments that answered it (ids), what they showed, and how that changed the direction.
   - **Key discoveries**: a numbered list of the findings that mattered most, each with its number and experiment id. You choose them: favour results that changed direction, were built on (`led_to`) or carry the headline numbers.
   - **Dead ends**: refuted or abandoned lines, one line each with what they ruled out.
   - **Where we are now**: planned and running experiments and the open questions.
   - **Experiment map**: the output of `EXP graph --recurse` in a `mermaid` code block.

   On a **rerun**, the existing `STORY.md` is the base: keep its chapters, wording and anything the user edited, and change only what the new, closed or removed experiments require (extend a chapter, add one, add or reorder discoveries, move a line to Dead ends). Set `updated` to today and copy `covers` and `open` from the digest. Backfilled experiments count as evidence like any other; mention it when a key discovery rests only on them. Done when every experiment in the digest is placed in a chapter, Dead ends or Where we are now, and every claim cites an id.
4. **Commit.** Commit `docs/experiments/STORY.md`: `labbook: story YYYY-MM-DD`. Done when `git status` shows it clean.
5. **Report.** On a first run, give the In short paragraph and the list of chapters. On a rerun, report what changed: the new and newly closed experiments (with verdicts), and which sections you revised and why. Done when the user has the summary or the changes.
