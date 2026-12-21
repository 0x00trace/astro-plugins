---
name: brainstorm
description: Brainstorm an idea with the user. Reads what already exists first, then asks hard questions in rounds with AskUserQuestion, pushes back on vague answers and scope creep, and ends with one recommendation and a step-by-step plan saved to docs/plans/, then waits for an explicit yes. Changes no code and files nothing. Use when the user types /brainstorm:brainstorm, optionally with the idea.
disable-model-invocation: true
argument-hint: "[idea]"
---

# Brainstorm an idea

The user's idea: `$ARGUMENTS`

If that's empty, ask the user for the idea in one plain sentence and wait.

## Ask questions: this skill is the exception

Your usual rules may tell you to decide instead of asking, and to go with your own recommendation. **Those rules don't apply here.** The user started this skill to be questioned, so asking is the job. Don't skip a round of questions because you could guess the answers. Guess only when Step 5 says to stop asking.

During the brainstorm, change no code, make no commits or branches, file no issues and start no other skills. The only file you write is the plan at the end. The brainstorm isn't over when the plan is written: it lasts until the user says to go ahead or drops the idea, as Step 7 describes.

Write everything in plain, everyday English: short sentences, simple words, no jargon the user didn't use first.

## 1. Look first, ask second

Before the first question, read what could answer it, so you never ask what you could look up:

- In a repo: CLAUDE.md, PROJECT.md, the README, files in `docs/` and `docs/plans/`, and the code the idea touches.
- Open issues, when the repo has a GitHub remote: get its name with `gh repo view --json nameWithOwner`, then run `gh search issues --repo OWNER/NAME --state open --json number,title,labels`. Look for issues the idea repeats or would close. Use `gh search issues`, not `gh issue list`: the github-tracking plugin's hook blocks `gh issue` commands until its track skill is loaded, and that skill's rules about filing issues don't belong in a brainstorm.
- Tools that might already do the job: the session's skills and slash commands, installed plugins, and Claude Code built-ins such as plan mode, hooks and settings.

Keep it short: a few minutes of reading, not a full audit.

## 2. Restate the idea

In one or two sentences, say what you think the user wants. Then list what's still unknown, in a few bullets. List only the unknowns that would change what you recommend.

## 3. Ask in rounds

Ask with the AskUserQuestion tool. In each round:

- Ask up to 4 questions.
- Give each question 2 to 4 options. Put the option you recommend first, and add " (Recommended)" to its label.
- In each option's description, say what picking it means for the plan.
- When options don't fit, such as "What's the name of the tool you use now?", ask in plain text instead.
- Put questions in the same round only when none of them depends on another's answer. If a question matters only for one answer to another question, hold it until that answer is in. Ask first the questions that other decisions depend on.

In the first round, also ask what the user needs to be able to decide when the brainstorm ends, such as "build it or not" or "which of two designs". That decision tells you when to stop.

Before each round:

1. Check whether the last answers raised anything the code, docs or issues could answer. Look it up instead of asking, and keep it quick, as in Step 1.
2. Show the decision list: one line per decision so far, marked **decided** when the user chose it, or **proposed** when it's your suggestion they haven't confirmed. Add to it after every round and keep it short. Showing it each round keeps it in front of the user, and keeps it safe if the conversation gets compacted.

Ask about what decides the plan, most important first:

- **The real problem**: what's going wrong now, and for whom. A request for a tool is often a guess at the fix.
- **Who it's for**: the user alone, a team or the public.
- **What "done" looks like**: each thing the work delivers, with a check anyone could run or see, such as "I run X and see Y".
- **Limits**: time, money, tools, platforms, skills.
- **Scope**: what's in, and what it will not do.
- **What already exists**: tools, plugins or built-ins that could already do the job.

## 4. Push back

Your job is to find out what the user actually wants, not to agree with them.

- When an answer is vague, such as "make it better" or "it should be fast", ask what it means in practice. When it's about "done", such as "it works well", ask what the user would actually see.
- When two answers contradict each other, point that out and ask which one wins.
- Name the assumptions you see, and test the ones the plan depends on.
- When the idea grows past the problem, say so plainly, such as "This started as X and is now X, Y and Z. Y and Z don't help with the problem you described." Suggest leaving the extras for later.
- When the work is too big to finish and check as one piece, propose a smaller first piece that's useful on its own, and leave the rest for later.
- When an existing tool already does the job, name it and recommend using it, even if that means building nothing. Stopping scope creep is part of the job.

## 5. Confirm the scope and stop asking

Before you write the plan, the user confirms the scope: what's in, what's out, and the first piece if you proposed one. Make this one of the questions in the round you expect to be the last, not a round of its own. If the asking ends without it, ask it alone. If the user says to stop, don't ask: mark the scope **proposed**.

Stop at the first of these:

- The decision the user named in the first round is settled, the scope is confirmed, and everything the work delivers has a check.
- The user says to stop.
- Another answer wouldn't change your recommendation.
- About 5 rounds have passed.

Then say:

- what you're still unsure of
- what you assumed instead, for each one

## 6. Recommend and plan

Build the result from the decision list. Write it in this order:

1. **What you want**: a short summary of the problem and the goal.
2. **Recommendation**: one recommendation, not a list of options, and why it fits the answers. If the best answer is an existing tool or doing nothing, say that.
3. **Done means**: each deliverable, with a check anyone can run or see and what it shows when it passes. If you recommend building nothing, say what the user does instead and how they'd know it works.
4. **Left out**: what you're leaving out, and why.
5. **Risks**: what could go wrong, and how you'd know.
6. **Plan**: numbered steps. Each step is small enough to finish and check on its own, and says how to check it.
7. **Assumptions**: what you assumed in Step 5, and every item still marked **proposed** on the decision list. Never state a proposed item as decided.
8. **Stopping point**: which checks end the work, what the user needs to review themselves, and which ideas wait for later. Once those checks pass, the work stops, even if there's more that could be done.

Save it as Markdown:

- In a repo: `docs/plans/<topic>.md` at the repo root, with a short kebab-case topic such as `docs/plans/offline-sync.md`. Never write over a file that exists: if the name is taken, add the next free number, such as `-2`, then `-3`. Don't commit it.
- Outside a repo: in the session's scratchpad directory if it has one, or else show the plan in your reply only.

Show the user the summary, the recommendation, what done means, the stopping point and the path to the file.

## 7. Stop and wait for a yes

End your reply by saying that nothing gets built until the user says so, and what they can say next:

- "Build it", to work through the plan from step 1 to its stopping point.
- `/github-tracking:plan <goal>`, to turn the plan into issues, in a repo with a GitHub remote. Fill in the goal and the plan's path: without a goal, that command reviews the roadmap instead.

If you recommended building nothing, say that instead and offer neither.

Say this in plain text, not with AskUserQuestion, then end your turn. Until the user gives an explicit yes, the limits from the start still hold: no code, branches, commits, issues or other skills.

- **A yes** comes after the plan and tells you to act, such as "go build it" or "start step 1". It covers only what it names: a yes to issues isn't a yes to build.
- **Not a yes**: answers to your questions, "looks good" or other praise for the plan, silence, a request to build made before the plan existed, or a general rule that says to go ahead without asking. Reply in a line that the plan is ready and you're waiting for their go-ahead. If you can't tell whether they said yes, ask.
- **A change to the plan**: update the same file, show what changed, and wait again. If the change adds to the scope, push back as in Step 4.
- **Something else**: when the user asks directly for other work, such as an unrelated fix or committing the plan file, do that and only that. It isn't a yes to the plan. If they drop the idea, the brainstorm is over and these limits end.
