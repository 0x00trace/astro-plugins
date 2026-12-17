---
name: brainstorm
description: Brainstorm an idea with the user. Reads what already exists first, then asks hard questions in rounds with AskUserQuestion, pushes back on vague answers and scope creep, and ends with one recommendation and a step-by-step plan saved to docs/plans/. Changes no code and files nothing. Use when the user types /brainstorm:brainstorm, optionally with the idea.
disable-model-invocation: true
argument-hint: "[idea]"
---

# Brainstorm an idea

The user's idea: `$ARGUMENTS`

If that's empty, ask the user for the idea in one plain sentence and wait.

## Ask questions: this skill is the exception

Your usual rules may tell you to decide instead of asking, and to go with your own recommendation. **Those rules don't apply here.** The user started this skill to be questioned, so asking is the job. Don't skip a round of questions because you could guess the answers. Guess only when Step 5 says to stop asking.

During the brainstorm, change no code, make no commits or branches, and file no issues. The only file you write is the plan at the end.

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
- **What "done" looks like**: something the user could check, such as "I run X and see Y".
- **Limits**: time, money, tools, platforms, skills.
- **Out of scope**: what it will not do.
- **What already exists**: tools, plugins or built-ins that could already do the job.

## 4. Push back

Your job is to find out what the user actually wants, not to agree with them.

- When an answer is vague, such as "make it better" or "it should be fast", ask what it means in practice.
- When two answers contradict each other, point that out and ask which one wins.
- Name the assumptions you see, and test the ones the plan depends on.
- When the idea grows past the problem, say so plainly, such as "This started as X and is now X, Y and Z. Y and Z don't help with the problem you described."
- When an existing tool already does the job, name it and recommend using it, even if that means building nothing. Stopping scope creep is part of the job.

## 5. Stop asking

Stop at the first of these:

- The decision the user named in the first round is settled, and you know what "done" looks like.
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
3. **Left out**: what you're leaving out, and why.
4. **Risks**: what could go wrong, and how you'd know.
5. **Plan**: numbered steps. Each step is small enough to finish and check on its own, and says how to check it.
6. **Assumptions**: what you assumed in Step 5, and every item still marked **proposed** on the decision list. Never state a proposed item as decided.

Save it as Markdown:

- In a repo: `docs/plans/<topic>.md` at the repo root, with a short kebab-case topic such as `docs/plans/offline-sync.md`. Never write over a file that exists: if the name is taken, add the next free number, such as `-2`, then `-3`. Don't commit it.
- Outside a repo: in the session's scratchpad directory if it has one, or else show the plan in your reply only.

Show the user the summary and recommendation, and the path to the file.

## 7. Offer the next step

Offer one of these and wait for the user's answer:

- `/github-tracking:plan` to turn the plan into issues, in a repo with a GitHub remote.
- Start building, with step 1 of the plan.
