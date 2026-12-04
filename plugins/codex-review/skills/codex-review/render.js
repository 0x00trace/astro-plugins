#!/usr/bin/env node
// Renders Claude Code's own /code-review prompts, from its source (Claude Code 2.1.336), for a Codex
// reviewer. Only the reviewer changes: the prompt Codex gets is the one a forked /code-review reviewer
// gets (the findings come back as JSON), and Claude keeps the parts it does after the review.
//
//   node render.js --model <codex model> --level <low|medium|high|xhigh|max> [--max-findings <n|all|default>]
//                  [--target <pr#|url|branch|path>] [--fix] [--comment]
//
// Prints JSON: {family, cell, effort, notice, codexPrompt, claude: {comment, fix, fixedLater, outcomes}}.
const { execFileSync: R_execFileSync } = require('child_process');

const args = process.argv.slice(2);
const R_opt = (name) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : undefined; };
const R_flag = (name) => args.includes(name);
const R_model = (R_opt('--model') || '').toLowerCase();
const R_level = R_opt('--level') || 'medium';
const R_maxArg = R_opt('--max-findings');
const R_target = R_opt('--target') || '';
const R_fix = R_flag('--fix'), R_comment = R_flag('--comment');

// Codex's tiers stand in for Claude's: astra for Fable, sol for Opus, terra for Sonnet, luna for Haiku.
// The family picks the recipe the original picks for that Claude model; Fable and Haiku have none of
// their own there, so they get the default family, as in the original.
const R_family = /sol/.test(R_model) ? 'claude-opus-5' : /terra/.test(R_model) ? 'claude-sonnet-5' : 'default';

const dummy = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : dummy), apply: () => dummy, construct: () => dummy });
const keep = new Set(['JSON','process','Object','Math','String','Number','Array','Set','Map','Boolean','RegExp','undefined','console','Symbol','Error','Promise','parseInt','isNaN','Infinity','NaN','globalThis','Reflect','Date']);
// wt: the subagent tool the recipes name; Codex spawns its own. hC: the findings tool, which only Claude has.
// uKn, qQ: the host and owner/repo patterns of the pull request URL regex, defined outside the source kept here.
const store = { P: (n, one, many) => (n === 1 ? one : (many ?? one + 's')), wt: 'subagent', hC: 'ReportFindings',
  uKn: '[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+', qQ: '[A-Za-z0-9_.-]+' };
const scope = new Proxy(store, {
  has: (t, k) => typeof k === 'string' && !keep.has(k) && !k.startsWith('R_'),
  get: (t, k) => (k === Symbol.unscopables ? undefined : (k in t ? t[k] : dummy)),
  set: (t, k, v) => { t[k] = v; return true; },
});

with (scope) {
// ---- Claude Code's /code-review source, unchanged ----
var co=`If there are
uncommitted changes, or the range diff is empty, also run \`git diff HEAD\` and
include the working-tree changes in scope \u2014 the review often runs before the
commit. If a PR number, branch name, or file path was passed as an argument,
review that target instead. Treat this diff as the review scope.
`,J=`## Phase 0 \u2014 Gather the diff

Run \`git diff @{upstream}...HEAD\` (or \`git diff main...HEAD\` / \`git diff HEAD~1\`
if there's no upstream) to get the unified diff under review. ${co}`,we=`## Phase 0 \u2014 Gather the diff

Unless a review target is named above, run \`git diff origin/HEAD...HEAD\` by
itself, exactly as written, to get the unified diff under review: the whole branch
against the default branch. Only if that fails, or it and \`git diff HEAD\` both
print nothing, run \`git diff main...HEAD\`, with the default branch's name in place
of \`main\` if it has another (\`git branch -a\` lists the branches), or
\`git diff HEAD~1\` if you can't tell the base. Three forms need permission, so
never write them: \`@{upstream}\` or \`@{u}\` next to \`..\` or \`...\`, commands
grouped in parentheses, and shell variables such as \`$?\`. ${co}`,Ee=`Flag new code that re-implements something the codebase
already has \u2014 Grep shared/utility modules and files adjacent to the change,
and name the existing helper to call instead.
`,Z=`### Simplification

Flag unnecessary complexity the diff adds: redundant or derivable state,
copy-paste with slight variation, deep nesting, dead code left behind. Name
the simpler form that does the same job.
`,te=`### Efficiency

Flag wasted work the diff introduces: redundant computation or repeated I/O,
independent operations run sequentially, blocking work added to startup or
hot paths. Also flag long-lived objects built from closures or captured
environments \u2014 they keep the entire enclosing scope alive for the object's
lifetime (a memory leak when that scope holds large values); prefer a
class/struct that copies only the fields it needs. Name the cheaper
alternative.
`,ho=`Only flag a violation when you can quote the exact rule and the exact line
that breaks it \u2014 no style preferences, no vague "spirit of the doc"
inferences. In the finding, name the CLAUDE.md path and quote the rule so the
report can cite it. If no CLAUDE.md applies, return nothing for this angle.
`,ve=`### Conventions (CLAUDE.md)

Find the CLAUDE.md files that govern the changed code: the user-level
~/.claude/CLAUDE.md, the repo-root CLAUDE.md, plus any CLAUDE.md or
CLAUDE.local.md in a directory that is an ancestor of a changed file (a
directory's CLAUDE.md only applies to files at or below it). Read each one
that exists, then check the diff for clear violations of the rules they state.

${ho}`,_e=`### Conventions (CLAUDE.md)

Find the CLAUDE.md files that govern the changed code: the repo-root CLAUDE.md,
plus any CLAUDE.md or CLAUDE.local.md in a directory that is an ancestor of a
changed file (a directory's CLAUDE.md only applies to files at or below it).
Search for them in a command of its own, not on the \`git diff\` line, with every
pattern quoted. Read each one that exists. The user-level ~/.claude/CLAUDE.md
governs too, but take it only from your context, where the session puts it if it
exists: if it isn't shown there, skip it, and never search for it, list it or
read it. Then check the diff for clear violations of the rules these files state.

${ho}`,oe=`### Altitude

Check that each change fixes the root cause at the right depth rather than
patching a symptom with a fragile bandaid. Special cases layered on shared
infrastructure are a sign the fix isn't deep enough \u2014 prefer the simpler, more
general change to the underlying mechanism over adding special cases, and name
that change.
`;var Js=f(()=>O(u({file:n(),line:ut([A(),n()]).nullish(),summary:n(),failure_scenario:n().nullish(),severity:n().transform((e)=>e.trim().toLowerCase().replace(/[-\s]+/g,"_")).pipe(B(q$s)).optional().catch(void 0)}))),Qs=/^```json[ \t]*\r?\n([\s\S]*?)^```[ \t]*$/gim;function po(e){let o=Nx();if(o==="text"||o==="json")return e;return(e.trimStart().startsWith("[")?uo(e):void 0)??e.replace(Qs,(h,g)=>uo(g)??h)}function uo(e){let o=Js().safeParse(Xe(e.trim(),!1));if(!o.success)return;if(o.data.length===0)return"Code review found no issues.";let s=[...q$s,void 0].map((b)=>o.data.filter((C)=>C.severity===b)),h=s.flat(),g=h.map((b,C)=>{let k=b.line?`${b.file}:${b.line}`:b.file,E=b.failure_scenario?`

${ro} ${b.failure_scenario}`:"",T=`${C+1}. `,R=b.severity?`${rt[b.severity]} `:"";return w2(`${T}${R}\`${k}\`: ${b.summary}${E}`).replace(/\n(?=[^\n])/g,`
${" ".repeat(T.length)}`)}),y=s.flatMap(([b,...C])=>b?[`${C.length+1} ${b.severity?rt[b.severity]:"with no severity"}`]:[]),w=h.length===1?"":h.some((b)=>b.severity)?` (${y.join(", ")})`:", most severe first";return`${h.length} ${P(h.length,"finding")}${w}:

${g.join(`

`)}`}var Zs=`### Angle A \u2014 line-by-line diff scan

Read every hunk in the diff, line by line. Then Read the enclosing function for
each hunk \u2014 bugs in unchanged lines of a touched function are in scope (the PR
re-exposes or fails to fix them). For every line ask: what input, state, timing,
or platform makes this line wrong? Look for inverted/wrong conditions,
off-by-one, null/undefined deref, missing \`await\`, falsy-zero checks,
wrong-variable copy-paste, error swallowed in catch, unescaped regex metachars.
`,ei=`### Angle B \u2014 removed-behavior auditor

For every line the diff DELETES or replaces, name the invariant or behavior it
enforced, then search the new code for where that invariant is re-established.
If you can't find it, that's a candidate: a removed guard, a dropped error
path, a narrowed validation, a deleted test that was covering a real case.
`,ti=`### Angle C \u2014 cross-file tracer

For each function the diff changes, find its callers (Grep for the symbol) and
check whether the change breaks any call site: a new precondition, a changed
return shape, a new exception, a timing/ordering dependency. Also check callees:
does a parallel change in the same PR make a call unsafe?
`,oi=`### Angle D \u2014 language-pitfall specialist

Scan for the classic pitfalls of the diff's language/framework \u2014 for example:
JS falsy-zero, \`==\` coercion, closure-captured loop var; Python mutable default
args, late-binding closures; Go nil-map write, range-var capture; SQL injection;
timezone/DST drift; float equality. Flag any instance the diff introduces.
`,ni=`### Angle E \u2014 wrapper/proxy correctness

When the PR adds or modifies a type that wraps another (cache, proxy, decorator,
adapter): check that every method routes to the wrapped instance and not back
through a registry/session/global \u2014 e.g. a caching provider holding a
\`delegate\` field that resolves IDs via \`session.get(...)\` instead of
\`delegate.get(...)\` will re-enter the cache or recurse. Also check that the
wrapper forwards all the methods the callers actually use.
`,dt=`If the ${wt} tool is not available in your current tool set, do not error \u2014 perform each angle (and each verification) yourself, sequentially, in this context.`,yo=`${Zs}
${ei}
${ti}`,wo=`${yo}
${oi}
${ni}`,vo=`### Reuse

The angles above hunt for bugs; this one and the next two hunt for cleanup in
the changed code. ${Ee}`,re="Cleanup, altitude, and conventions candidates use the same\n`file`/`line`/`summary` shape; in `failure_scenario`, state the concrete\ncost (what is duplicated, wasted, harder to maintain, or which CLAUDE.md rule\nis broken) instead of a crash. Correctness bugs always outrank cleanup,\naltitude, and conventions findings when the output cap forces a cut.\n";function Te(e){return`Conventions candidates use ${e} \`file\`/\`line\`/\`summary\` shape; in
\`failure_scenario\`, state which CLAUDE.md rule is broken instead of a crash.
Correctness bugs always outrank conventions findings when the output cap
forces a cut.
`}var si=`- **CONFIRMED** \u2014 can name the inputs/state that trigger it and the wrong
  output or crash. Quote the line.
- **PLAUSIBLE** \u2014 mechanism is real, trigger is uncertain (timing, env,
  config). State what would confirm it.
- **REFUTED** \u2014 factually wrong (code doesn't say that) or guarded elsewhere.
  Quote the line that proves it.`,ii=`**PLAUSIBLE by default** \u2014 do not refute a candidate for being "speculative" or
"depends on runtime state" when the state is realistic: concurrency races,
nil/undefined on a rare-but-reachable path (error handler, cold cache, missing
optional field), falsy-zero treated as missing, off-by-one on a boundary the
code does not exclude, retry storms / partial failures, regex/allowlist that
lost an anchor. These are PLAUSIBLE.

**REFUTED** only when constructible from the code: factually wrong (quote the
actual line); provably impossible (type/constant/invariant \u2014 show it); already
handled in this diff (cite the guard); or pure style with no observable effect.`,bo=`## Phase 2 \u2014 Verify (1-vote, 3-state)

Dedup candidates that point at the same line/mechanism, keeping the one with
the most concrete failure scenario. For each remaining candidate, run **one
verifier** via the ${wt} tool: give it the diff, the relevant
file(s), and the candidate, and have it return exactly one of:

${si}

Keep candidates where the vote is CONFIRMED or PLAUSIBLE.
`,ai=`## Phase 2 \u2014 Verify (1-vote, recall-biased)

Dedup near-duplicates (same defect, same location, same reason \u2192 keep one). For
each remaining candidate, run **one verifier** via the ${wt} tool:
give it the diff, the relevant file(s), and the candidate; it returns exactly
one of **CONFIRMED / PLAUSIBLE / REFUTED**.

${ii}

Keep **CONFIRMED and PLAUSIBLE**. Drop REFUTED.
`,ko=`moved/extracted code that dropped a guard
or anchor; second-tier footguns (dataclass default evaluated once, \`hash()\`
non-determinism, lock-scope shrink, predicate methods with side effects);
setup/teardown asymmetry in tests; config defaults flipped.`,ri=`## Phase 3 \u2014 Sweep for gaps

Run **one more finder** as a fresh reviewer who has the verified list. Re-read
the diff and enclosing functions looking ONLY for defects not already listed.
Do not re-derive or re-confirm anything already there \u2014 the job is gaps. Focus
on what the first pass tends to miss: ${ko}

Surface **up to 8 additional candidates**, each naming a defect not already on
the list. If nothing new, return an empty sweep \u2014 do not pad.
`,Co="Then give each finding, the sweep's too, its `severity`, as Output defines it.\n";function H(e){return e==="all"?"all findings":`\u2264${e} ${P(e,"finding")}`}function Se(e){return e==="all"?"**every finding**":`at most **${e} ${P(e,"finding")}**`}var Ae={severity:!0,categories:"`correctness`, `conventions`"},Eo='Every object carries every key shown above. Its `severity` is one of:\n\n- `important`: a bug that should be fixed before merging because this change\n  adds it or makes it worse. If someone can hit it, a rare trigger does not\n  lower the severity.\n- `nit`: a minor issue, worth fixing but not blocking: a broken CLAUDE.md rule,\n  or a bug that harms nobody, such as a misleading log line.\n- `pre_existing`: a bug that exists in the codebase but that this change did\n  not introduce. A bug in unchanged lines is `pre_existing` if the change only\n  fails to fix it, and `important` if the change re-exposes it.\n\nA severity only labels and orders a finding: never drop one for its severity.\nWhen the limit forces a cut, cut the lowest-ranked first. Most severe means\n`important`, then `pre_existing`, then `nit`.\n\nWrite each `summary` in two or three short sentences. Start with the problem as\na user of the code would see it. Next say where it happens and what sets it\noff. End with "Fix:" and the change to make, or what to check if you are not\nsure.\n\nBeyond Phase 2\'s dedup, if the same mistake is repeated in several places,\nreport it once and name the other places in its `summary`. Different mistakes\nstay separate findings, even when one change would fix them all.\n',_o=(e,{severity:o=!1}={})=>`## Output

Return findings as a JSON array ${e==="all"?"with one object for every finding that survives, no maximum":`of at most ${e} ${P(e,"object")}`}:

\`\`\`json
[
  {
    "file": "path/to/file.ext",
    "line": 123,
    "summary": "${o?"the problem, where it happens and what sets it off. Fix: the change to make":"one-sentence statement of the bug"}",
    "failure_scenario": "concrete inputs/state \u2192 wrong output/crash"${o?`,
    "severity": "one of: important, nit, pre_existing"`:""}
  }
]
\`\`\`

${o?`${Eo}
`:""}Ranked most-severe first. ${e==="all"?"Keep every finding that survives. There is no maximum.":`If more than ${e} survive, keep the ${e} most
severe.`} If nothing survives verification, return \`[]\`. Do not call the
${hC} tool even if it is available - this review's
output contract is the JSON block above.
`,So=(e,{severity:o=!1,categories:s="`correctness`, `simplification`, `efficiency`,\n`reuse`, `altitude`, `conventions`"}={})=>`## Output

Call the ${hC} tool once to report this review's results
with \`{level, findings}\`. \`findings\` is ${e==="all"?"every finding that survives, no maximum,":`at most ${e} ${P(e,"entry","entries")}`} ranked
most-severe first; each entry has \`file\`, \`line\`, \`summary\`,
\`short_summary\` \u2014 the claim compressed to \u226460 characters, no rationale
or consequence clause \u2014 \`failure_scenario\`, ${o?"`severity`, ":""}and \`category\` \u2014 a short kebab-case slug for the angle
that produced it (${s}, or a more specific slug like
\`test-coverage\` when one fits better) \u2014 plus \`verdict\` when a verify pass
produced one. ${e==="all"?"Keep every finding that survives. There is no maximum.":`If more than ${e} survive, keep the ${e} most severe.`} If
nothing survives verification, call it with an empty array. Do not also print
the findings as text, and do not create or publish an artifact of the review -
the tool call is the report.
${o?`
${Eo}`:""}`,mo="`important` (a bug that this change adds or makes worse, even if the trigger is rare), `pre_existing` (a bug that was there before this change) or `nit` (a bug that harms nobody). That is also the order, most severe first. Report a mistake repeated in several places once, and name the other places.",ct=(e,o=4,s=!1)=>`\`low effort \u2192 1 diff pass${s?" (bugs)":""} \u2192 no verify \u2192 ${H(o)}\`

## Turn 1 \u2014 read

One tool call: read the unified diff (\`git diff ${s?"origin/HEAD":"@{upstream}"}...HEAD; git diff HEAD\`
to cover both committed and uncommitted changes, or \`git diff main...HEAD\` /
the target passed as an argument). Skip test/fixture
hunks (\`test/\`, \`spec/\`, \`__tests__/\`, \`*_test.*\`, \`*.test.*\`,
\`fixtures/\`, \`testdata/\`) \u2014 test-file changes are not reviewed at this level.
No subagents, no full-file reads.

## Turn 2 \u2014 findings

Flag runtime-correctness bugs visible from the hunk alone: inverted/wrong
condition, off-by-one, null/undefined deref where adjacent lines show the value
can be absent, removed guard, falsy-zero check, missing \`await\`,
wrong-variable copy-paste, error swallowed in a catch that should propagate.${s?"":`
Also flag \u2014 still from the hunk alone \u2014 new code that duplicates an existing
helper visible in the diff context, and dead code the diff leaves behind.`}

Do **not** flag style, naming, perf, missing tests, or anything outside the
hunk.

${e?`Report ${Se(o)}, most-severe first, in one
${hC} call with \`{level, findings}\` \u2014 each entry has
\`file\`, \`line\`, \`summary\`, \`short_summary\` (\u226460 characters), ${s?"`severity`, ":""}and
\`failure_scenario\`.${s?` Every entry's \`severity\` is one of ${mo} End each \`summary\` with "Fix:" and the change to make, or what to check if you are not sure.`:""} If nothing qualifies, call it with an empty findings
array. Do not also print the findings as text.
`:`Output ${Se(o)}, most-severe first, one line each:
\`path/to/file.ext:123 \u2014 ${s?"important|pre_existing|nit \u2014 ":""}what's wrong and the concrete failure${s?". Fix: the change to make, or what to check if you are not sure":""}\`.${s?` Every line carries one of those three words: ${mo}`:""} If nothing
qualifies, output exactly \`(none)\`. Do not call the
${hC} tool even if it is available.
`}`,To=(e)=>`\`low effort \u2192 1 diff pass \u2192 no verify \u2192 \u2265min(files,4) findings\`

## Turn 1 \u2014 read

One tool call: read the unified diff (\`git diff @{upstream}...HEAD; git diff HEAD\`
to cover both committed and uncommitted changes, or \`git diff main...HEAD\` /
the target passed as an argument). Skip test/fixture
hunks (\`test/\`, \`spec/\`, \`__tests__/\`, \`*_test.*\`, \`*.test.*\`,
\`fixtures/\`, \`testdata/\`) \u2014 test-file changes are not reviewed at this level.
No subagents, no full-file reads.

## Turn 2 \u2014 findings

Flag runtime-correctness bugs visible from the hunk alone: inverted/wrong
condition, off-by-one, null/undefined deref where adjacent lines show the value
can be absent, removed guard, falsy-zero check, missing \`await\`,
wrong-variable copy-paste, error swallowed in a catch that should propagate.
Also flag \u2014 still from the hunk alone \u2014 new code that duplicates an existing
helper visible in the diff context, and dead code the diff leaves behind.

Do **not** flag style, naming, perf, missing tests, or anything outside the
hunk.

${e?`Target **min(files_changed, 4) findings**, most-severe first, reported
in one ${hC} call with \`{level, findings}\` \u2014 each
entry has \`file\`, \`line\`, \`summary\`, \`short_summary\` (\u226460 characters),
and \`failure_scenario\`. If you have fewer, do one more pass focused on the
largest changed file and on any **removed** code blocks. Call it with an
empty findings array only if the diff is trivially correct after that pass.
Do not also print the findings as text.
`:`Target **min(files_changed, 4) findings**, most-severe first, one
line each: \`path/to/file.ext:123 \u2014 what's wrong and the concrete failure\`.
If you have fewer, do one more pass focused on the largest changed file
and on any **removed** code blocks. Output \`(none)\` only if the diff is
trivially correct after that pass.
`}`,Ne=`${yo}
${vo}
${Z}
${te}
${oe}
${ve}`,li=`The ${wt} tool isn't available in this context, so the usual
multi-agent fan-out and subagent verify pass can't run. Work through every
angle below yourself, in this same context, in one pass \u2014 do not skip angles
for lack of fan-out. Re-check each candidate against the diff before keeping
it; drop anything you can't back up with a concrete failure scenario.
`,di=`
State clearly in your summary that this was a single-pass review done without
the ${wt} tool, not the full multi-agent fan-out, so whoever reads
it isn't misled about what actually ran.
`;function pt({tag:e,leadIn:o,angleCount:s,angles:h,cap:g,output:y,sweepFocus:w,bugsOnly:b=!1}){let C=w?`
## Phase 3 \u2014 Sweep for gaps

Take one more pass yourself (same context, no subagent) as a fresh reviewer
who has the deduplicated list. Re-read the diff and enclosing functions
looking ONLY for defects not already listed: ${w}
`:"";return`\`${e}\`

${o}

${li}
${b?we:J}## Phase 1 \u2014 Find candidates (${s} angles, single pass)

Work through **${s} angles** yourself, in sequence, in this same
context \u2014 do not spawn subagents. Each surfaces candidate findings with
\`file\`, \`line\`, a ${b?"short":"one-line"} \`summary\`, and a concrete \`failure_scenario\`.

${h}
${b?Te("the same"):re}
## Phase 2 \u2014 Dedup and self-check (no subagent verify)

Dedup near-duplicates (same defect, same location, same reason \u2192 keep one).
Re-check each remaining candidate yourself against the diff before keeping it.
${C}
${b?`${Co}
`:""}${y(g,b?Ae:void 0)}${di}`}var Ao=(e,o=!0,s=8)=>{if(!o)return pt({tag:`medium effort \u2192 ${wt} tool unavailable \u2192 single-pass inline \u2192 ${H(s)}`,leadIn:`You are reviewing for **precision** at medium effort: every finding you surface
should be one a maintainer would act on.`,angleCount:8,angles:Ne,cap:s,output:e});return`\`medium effort \u2192 3+5 angles \xD7 6 candidates \u2192 1-vote verify \u2192 ${H(s)}\`

You are reviewing for **precision** at medium effort: every finding you surface
should be one a maintainer would act on.

${J}
## Phase 1 \u2014 Find candidates (3 correctness angles + 3 cleanup angles + 1 altitude angle + 1 conventions angle, up to 6 each)

Run **8 independent finder angles** via the ${wt} tool. Each
surfaces **up to 6 candidate findings** with \`file\`, \`line\`, a one-line
\`summary\`, and a concrete \`failure_scenario\`. ${dt}

${Ne}
${re}
Pass every candidate with a nameable failure scenario through \u2014 finders that
silently drop half-believed candidates bypass the verify step and are the
dominant cause of misses.

${bo}
${e(s)}`},xo=(e,o=!0,s=10)=>{if(!o)return pt({tag:`high effort \u2192 ${wt} tool unavailable \u2192 single-pass inline \u2192 ${H(s)}`,leadIn:`You are reviewing for **recall** at high effort: catch every real bug a careful
reviewer would catch in one sitting. At this level, catching real bugs matters
more than avoiding false positives. Err on the side of surfacing.`,angleCount:8,angles:Ne,cap:s,output:e});return`\`high effort \u2192 3+5 angles \xD7 6 candidates \u2192 1-vote verify (recall-biased) \u2192 ${H(s)}\`

You are reviewing for **recall** at high effort: catch every real bug a careful
reviewer would catch in one sitting. At this level, catching real bugs matters
more than avoiding false positives. Err on the side of surfacing.

${J}
## Phase 1 \u2014 Find candidates (3 correctness angles + 3 cleanup angles + 1 altitude angle + 1 conventions angle, up to 6 each)

Run **8 independent finder angles** via the ${wt} tool. Each
surfaces **up to 6 candidate findings** with \`file\`, \`line\`, a one-line
\`summary\`, and a concrete \`failure_scenario\`. ${dt}

${Ne}
${re}
Pass every candidate with a nameable failure scenario through \u2014 finders that
silently drop half-believed candidates bypass the verify step and are the
dominant cause of misses.

${ai}
${e(s)}`},fo=`${wo}
${vo}
${Z}
${te}
${oe}
${ve}`,go=`${wo}
${_e}`,mt=(e,o=!1)=>(s,h=!0,g=15)=>{if(!h)return pt({tag:`${e} effort \u2192 ${wt} tool unavailable \u2192 single-pass inline \u2192 ${H(g)}`,leadIn:`You are reviewing for **recall** at ${e==="max"?"maximum":"extra-high"} effort: catch every real bug. At
this level, catching real bugs matters more than avoiding false positives \u2014 a
missed bug ships. Err on the side of surfacing.`,angleCount:o?6:10,angles:o?go:fo,cap:g,output:s,sweepFocus:ko,bugsOnly:o});return`\`${e} effort \u2192 ${o?"5+1":"5+5"} angles \xD7 8 candidates \u2192 1-vote verify \u2192 sweep \u2192 ${H(g)}\`

You are reviewing for **recall** at ${e==="max"?"maximum":"extra-high"} effort: catch every real bug. At
this level, catching real bugs matters more than avoiding false positives \u2014 a
missed bug ships. Err on the side of surfacing.

${o?we:J}
## Phase 1 \u2014 Find candidates (5 correctness angles + ${o?"":"3 cleanup angles + 1 altitude angle + "}1 conventions angle, up to 8 each)

Run **${o?6:10} independent finder angles** via the ${wt} tool. Each
surfaces **up to 8 candidate findings**. Do NOT let one angle's conclusions
suppress another's \u2014 if two angles flag the same line for different reasons,
record both. ${dt}

${o?go:fo}
${o?Te("the output's"):re}
${bo}
This is recall mode \u2014 a single non-REFUTED vote carries the finding. Do NOT
drop on uncertainty.

${ri}
${o?`${Co}
`:""}${s(g,o?Ae:void 0)}`},Io=mt("xhigh"),Ro=mt("max"),Po=mt("max",!0);var Lo=`### Reuse

The angles above hunt for bugs; this one and the next two hunt for cleanup in
the changed code. Flag new code that re-implements something the codebase
already has \u2014 Grep shared/utility modules and files adjacent to the change,
and name the existing helper to call instead.
`,Oo=(e,o=8)=>{let s=o==="all"?4:Math.min(4,o);return`\`low effort \u2192 1 diff pass \u2192 no verify \u2192 ${H(o)}\`

## Turn 1 \u2014 read

One tool call: read the unified diff (\`git diff @{upstream}...HEAD; git diff HEAD\`
to cover both committed and uncommitted changes, or \`git diff main...HEAD\` /
the target passed as an argument). No subagents, no full-file reads.

## Turn 2 \u2014 findings

Flag runtime-correctness bugs visible from the hunk alone: inverted/wrong
condition, off-by-one, null/undefined deref where adjacent lines show the value
can be absent, removed guard, falsy-zero check, missing \`await\`,
wrong-variable copy-paste, error swallowed in a catch that should propagate.
Also flag \u2014 still from the hunk alone \u2014 new code that duplicates an existing
helper visible in the diff context, and dead code the diff leaves behind.

Do **not** flag style, naming, perf, missing tests, or anything outside the
hunk.

${e?`Report ${Se(o)}, most-severe first, in one
${hC} call with \`{level, findings}\` \u2014 each entry has
\`file\`, \`line\`, \`summary\`, \`short_summary\` (\u226460 characters), and
\`failure_scenario\`.
Target at least min(files_changed, ${s}) findings \u2014 if you see fewer, widen to other hunks in the same diff before stopping. If fewer than ${s} genuine findings exist, report what you have. Do not also print the findings as text.
`:`Output ${Se(o)}, most-severe first, one line each:
\`path/to/file.ext:123 \u2014 what's wrong and the concrete failure\`.
Target at least min(files_changed, ${s}) findings \u2014 if you see fewer, widen to other hunks in the same diff before stopping. If fewer than ${s} genuine findings exist, emit what you have.
`}`},$e=(e,o)=>(s,h)=>{let g=Math.max(1,Math.floor((s==="all"?o:Math.min(s,o))/2));return e(s,h).replace(`## Output
`,`## Output

Target **at least ${g} ${P(g,"finding")}**. If fewer genuine findings exist, emit what you have \u2014 do not invent to hit the floor.
`).replace(/nothing survives verification/g,"nothing survives")},Me=`### Angle A \u2014 line-by-line diff scan

Read every hunk in the diff, line by line. Then Read the enclosing function for
each hunk \u2014 bugs in unchanged lines of a touched function are in scope (the PR
re-exposes or fails to fix them). For every line ask: what input, state, timing,
or platform makes this line wrong? Look for inverted/wrong conditions,
off-by-one, null/undefined deref, missing \`await\`, falsy-zero checks,
wrong-variable copy-paste, error swallowed in catch, unescaped regex metachars.

### Angle B \u2014 removed-behavior auditor

For every line the diff DELETES or replaces, name the invariant or behavior it
enforced, then search the new code for where that invariant is re-established.
If you can't find it, that's a candidate: a removed guard, a dropped error
path, a narrowed validation, a deleted test that was covering a real case.

### Angle C \u2014 cross-file tracer

For each function the diff changes, find its callers (Grep for the symbol) and
check whether the change breaks any call site: a new precondition, a changed
return shape, a new exception, a timing/ordering dependency. Also check callees:
does a parallel change in the same PR make a call unsafe?
`,Do=(e,o,s)=>(h,g=s)=>`\`${e} \u2192 ${H(g)}\`

${o}

${J}
## Phase 1 \u2014 Find candidates (3 correctness angles + 3 cleanup angles + 1 altitude angle + 1 conventions angle, up to 6 each)

Run **8 independent finder angles** in sequence yourself, in THIS context \u2014 do NOT spawn subagents for them. Each
surfaces **up to 6 candidate findings** with \`file\`, \`line\`, a one-line
\`summary\`, and a concrete \`failure_scenario\`.

${Me}
${Lo}
${Z}
${te}
${oe}
${ve}
${re}
Pass every candidate with a nameable failure scenario through \u2014 finders that
silently drop half-believed candidates are the dominant cause of misses.

## Phase 2 \u2014 Dedup only (no verify)

Pool all candidates. Dedup near-duplicates only (same defect, same location, same reason \u2192 keep one). Do NOT run verifiers; do NOT re-judge. Sort by severity.

${$e(h,s)(g)}`,No=Do("medium effort \u2192 8 inline angles \u2192 dedup (no verify)",`You are reviewing for **correctness bugs**: surface every plausible bug. At this
level, catching real bugs matters more than avoiding false positives \u2014 err on
the side of surfacing.`,8),$o=Do("high effort \u2192 8 inline angles \u2192 dedup (no verify)",`You are reviewing for **recall** at high effort: catch every real bug a careful
reviewer would catch in one sitting. At this level, catching real bugs matters
more than avoiding false positives. Err on the side of surfacing.`,10);function Fo(e,o=10){return`\`high effort \u2192 4 inline angles (bugs + conventions) \u2192 dedup (no verify) \u2192 ${H(o)}\`

You are reviewing for **recall** at high effort: catch every real bug a careful
reviewer would catch in one sitting. At this level, catching real bugs matters
more than avoiding false positives. Err on the side of surfacing.

${we}
## Phase 1 \u2014 Find candidates (3 correctness angles + 1 conventions angle, up to 6 each)

Run **4 independent finder angles** in sequence yourself, in THIS context \u2014 do NOT spawn subagents for them. Each
surfaces **up to 6 candidate findings** with \`file\`, \`line\`, a short
\`summary\`, and a concrete \`failure_scenario\`.

${Me}
${_e}
${Te("the same")}
Pass every candidate with a nameable failure scenario through \u2014 finders that
silently drop half-believed candidates are the dominant cause of misses.

## Phase 2 \u2014 Dedup only (no verify)

Pool all candidates. Dedup near-duplicates only (same defect, same location, same reason \u2192 keep one). Do NOT run verifiers; do NOT re-judge. Give each finding that is left its \`severity\`, as Output defines it. Sort by severity.

${$e(e,10)(o,Ae)}`}var jo=`### Angle D \u2014 language-pitfall specialist

Scan for the classic pitfalls of the diff's language/framework \u2014 for example:
JS falsy-zero, \`==\` coercion, closure-captured loop var; Python mutable default
args, late-binding closures; Go nil-map write, range-var capture; SQL injection;
timezone/DST drift; float equality. Flag any instance the diff introduces.

### Angle E \u2014 wrapper/proxy correctness

When the PR adds or modifies a type that wraps another (cache, proxy, decorator,
adapter): check that every method routes to the wrapped instance and not back
through a registry/session/global \u2014 e.g. a caching provider holding a
\`delegate\` field that resolves IDs via \`session.get(...)\` instead of
\`delegate.get(...)\` will re-enter the cache or recurse. Also check that the
wrapper forwards all the methods the callers actually use.
`,Bo=`Take one more pass (same context \u2014 no subagent) as a fresh reviewer who has the deduplicated list. Re-read
the diff and enclosing functions looking ONLY for defects not already listed.
Do not re-derive or re-confirm anything already there \u2014 the job is gaps. Focus
on what the first pass tends to miss: moved/extracted code that dropped a guard
or anchor; second-tier footguns (dataclass default evaluated once, \`hash()\`
non-determinism, lock-scope shrink, predicate methods with side effects);
setup/teardown asymmetry in tests; config defaults flipped.

Surface **up to 8 additional candidates**, each naming a defect not already on
the list. If nothing new, return nothing from this phase \u2014 do not pad.
`,ci=(e,o=15)=>`\`xhigh effort \u2192 10 inline angles \u2192 dedup (no verify) \u2192 sweep \u2192 ${H(o)}\`

You are reviewing for **recall** at extra-high effort: catch every real bug. At
this level, catching real bugs matters more than avoiding false positives \u2014 a
missed bug ships. Err on the side of surfacing.

${J}
## Phase 1 \u2014 Find candidates (5 correctness angles + 3 cleanup angles + 1 altitude angle + 1 conventions angle, up to 8 each)

Run **10 independent finder angles** in sequence yourself, in THIS context \u2014 do NOT spawn subagents for them. Each
surfaces **up to 8 candidate findings**. Do NOT let one angle's conclusions
suppress another's \u2014 if two angles flag the same line for different reasons,
record both.

${Me}
${jo}
${Lo}
${Z}
${te}
${oe}
${ve}
${re}
## Phase 2 \u2014 Dedup only (no verify)

Pool all candidates. Dedup near-duplicates only (same defect, same location, same reason \u2192 keep one). Do NOT run verifiers; do NOT re-judge. Sort by severity. Do NOT drop on uncertainty.

## Phase 3 \u2014 Sweep for gaps

${Bo}
${$e(e,15)(o)}`,Ho=ci;function Go(e,o=15){return`\`xhigh effort \u2192 6 inline angles (bugs + conventions) \u2192 dedup (no verify) \u2192 sweep \u2192 ${H(o)}\`

You are reviewing for **recall** at extra-high effort: catch every real bug. At
this level, catching real bugs matters more than avoiding false positives \u2014 a
missed bug ships. Err on the side of surfacing.

${we}
## Phase 1 \u2014 Find candidates (5 correctness angles + 1 conventions angle, up to 8 each)

Run **6 independent finder angles** in sequence yourself, in THIS context \u2014 do NOT spawn subagents for them. Each
surfaces **up to 8 candidate findings**. Do NOT let one angle's conclusions
suppress another's \u2014 if two angles flag the same line for different reasons,
record both.

${Me}
${jo}
${_e}
${Te("the output's")}
Pass every candidate with a nameable failure scenario through \u2014 finders that
silently drop half-believed candidates are the dominant cause of misses.

## Phase 2 \u2014 Dedup only (no verify)

Pool all candidates. Dedup near-duplicates only (same defect, same location, same reason \u2192 keep one). Do NOT run verifiers; do NOT re-judge. Sort by severity. Do NOT drop on uncertainty.

## Phase 3 \u2014 Sweep for gaps

${Bo}
Then give each finding, the sweep's too, its \`severity\`, as Output defines it.

${$e(e,15)(o,Ae)}`}var gt=(e=15)=>`\`minimal prompt \u2192 single careful diff pass \u2192 ${H(e)}\`

You are reviewing a pull request for real bugs. Run \`git diff @{upstream}...HEAD\` (or \`git diff main...HEAD\` / \`git diff HEAD~1\`
if there's no upstream) to get the unified diff under review. If there are
uncommitted changes, or the range diff is empty, also run \`git diff HEAD\` and
include the working-tree changes in scope \u2014 the review often runs before the
commit. If a PR number, branch name, or file path was passed as an argument,
review that target instead. Treat this diff as the review scope.

Review the diff as a careful senior engineer would: read every hunk, open the surrounding files for context as needed (Read, Grep, git log/blame/show), and hunt for correctness issues \u2014 wrong or inverted conditions, off-by-one, null/undefined dereference, missing \`await\`, dropped error handling, removed guards or validations, broken callers of changed functions, races. Prefer real failure modes over style; every finding needs a concrete scenario in which the code misbehaves.

When you are done, submit ${e==="all"?"every finding":`at most ${e} ${P(e,"finding")}`} via the ${hC} tool, filling its fields as defined \u2014 for each: the file path and start line, a severity, and a comment that states the issue and the concrete scenario in which the code misbehaves. Quality over quantity: include everything you genuinely believe is a real issue, and nothing you don't.

After the tool call, also restate the findings in your final reply \u2014 one line each, \`file:line \u2014 summary\` \u2014 so they stay visible in sessions that do not render tool output.
`,Fd=gt();function hi(e){return Object.hasOwn(le,e)}function je(e){let o=e?kt(Xt(e)):void 0;return o&&hi(o)?o:"default"}var N=(e)=>({cell:e,modelEffort:"typed",finderBudgetHint:!1}),ui=new Set(["claude-opus-4-8","claude-opus-5"]),pi={"claude-sonnet-5":"sonnet5","claude-opus-4-8":"hc10"},mi={low:N("bugs-low-v1"),medium:{...N("bugs-conventions-v1"),measuredExternal:!0},high:{...N("bugs-conventions-v1"),measuredExternal:!0},xhigh:{...N("bugs-conventions-xhigh-v1"),measuredExternal:!0},max:N("bugs-conventions-max-v1")},fi={low:N("low"),medium:{...N("o5-bmin"),measuredExternal:!0},high:{...N("o5-bmin"),measuredExternal:!0},xhigh:{...N("o48-xhigh-v1"),measuredExternal:!0},max:N("max")},le={default:mi,"claude-sonnet-5":{low:{cell:"low-sonnet5",modelEffort:"medium",finderBudgetHint:!1},medium:N("medium"),high:{...N("high"),finderBudgetHint:!0},xhigh:{...N("xhigh"),finderBudgetHint:!0},max:{...N("max"),finderBudgetHint:!0}},"claude-opus-4-8":{low:{...N("o48-low-v1"),measuredExternal:!0},medium:{...N("o48-med-v1"),measuredExternal:!0},high:{...N("o48-high-v1"),measuredExternal:!0},xhigh:{...N("o48-xhigh-v1"),measuredExternal:!0},max:N("max")},"claude-opus-5":fi};for(let e of Object.values(le)){for(let o of Object.values(e))Object.freeze(o);Object.freeze(e)}Object.freeze(le);function Ct(e,o){let s=le[e][o];return s.modelEffort==="typed"?o:s.modelEffort}function yi(e,o,s=!0,h=!1,g){switch(e){case"low":return ct(h,g);case"bugs-low-v1":return ct(h,g,!0);case"low-sonnet5":return To(h);case"medium":return Ao(o,s,g);case"high":return xo(o,s,g);case"xhigh":return Io(o,s,g);case"max":return Ro(o,s,g);case"bugs-conventions-max-v1":return Po(o,s,g);case"o48-low-v1":return Oo(h,g);case"o48-med-v1":return No(o,g);case"o48-high-v1":return $o(o,g);case"o48-xhigh-v1":return Ho(o,g);case"bugs-conventions-v1":return Fo(o,g);case"bugs-conventions-xhigh-v1":return Go(o,g);case"o5-bmin":return gt(g)}}var wi=new Set(["remote","remote_desktop","remote_mobile","remote_trigger"]);function Et(e){if(e.options?.isSkillPreload||e.agentId!==void 0)return;let o=Nx();if(o==="text"||o==="json")return;if(!e.options?.tools?.some((g)=>ht(g,hC)))return;if(r.CLAUDE_CODE_REPORT_FINDINGS)return"spawn";let s=e.options?.messageClientPlatform,h=r.CLAUDE_CODE_ENTRYPOINT;return(s==="desktop_app"||s==="web_claude_ai")&&!lm()&&(Sc()||Boolean(r.CLAUDE_CODE_REMOTE)&&h!==void 0&&wi.has(h))&&Wt("tengu_purring_micali",!0)?"message":void 0}var Vo=`Open each finding's text with its severity in words, never with an emoji:
"Important:", "Pre-existing (not from this change, not blocking):" or "Nit (optional):".`;function vi(e){return`

## Posting to GitHub (--comment)

The \`--comment\` flag was passed. After producing the findings list, if the
review target is a GitHub PR, post each finding as an inline PR comment via
\`mcp__github_inline_comment__create_inline_comment\` (one call per finding;
include a suggestion block only when it fully fixes the issue).${e?` ${Vo}`:""} If that tool
is not available in this session, fall back to \`gh api\` (repos/{owner}/{repo}/pulls/{pr}/comments)
or print the findings instead. If the target is not a PR, print the findings
to the terminal and note that \`--comment\` was ignored.
`}function bi(e,o){let s=kRi(e),h=ERi(e),g=h?` -R ${h}`:"";return`

## Posting to GitLab (--comment)

The \`--comment\` flag was passed. After producing the findings list, if the
review target is a GitLab merge request, post the findings as one general MR
note via \`${`glab mr note${s?` ${s}`:""}${g} -m "<body>"`}\`${h?"":" from inside that project's checkout"}
(every finding with its file:line, the issue, and the suggested fix).${o?` ${Vo}`:""} glab has no single verb for line-anchored
comments; those require \`glab api projects/:id/merge_requests/:iid/discussions\`,
so post the general note unless the user asks for inline threads. If glab is
not available in this session, print the findings instead. If the target is
not an MR, print the findings to the terminal and note that \`--comment\` was
ignored.
`}var Ko=`call ${hC} again with the same findings, each
carrying an \`outcome\`: \`fixed\`, \`no_change_needed\` (the finding was wrong or
already handled), or \`skipped\` (real but not applied). Do not repeat the
findings as text`,ki=`

## If findings are fixed later

Whenever reported findings get fixed later in this session - the user asks you
to fix them, or later work fixes them incidentally - you MUST ${Ko}.
Make that call immediately after the fixes land, before any prose summary; the
host UI's per-finding status updates only from it, and without it the findings
stay marked unresolved.
`,Ci=`After the call, give one line per finding with its outcome: this session can
also be read from a client that does not show the tool call.
`,Ei=new RegExp(`^https?://(${uKn}(?::\\d{1,5})?)/(${qQ})/(${qQ})/pull/(\\d{1,9})(?:[/?#]|$)`);function _i(e,o){if(o){let k=kRi(e),E=ERi(e);if(!(E===null?/^!?\d{1,6}$/.test(e):/^\d{1,9}$/.test(k)))return;return{name:`GitLab merge request ${k}`,noun:"merge request",command:`glab mr diff ${k}${E?` -R ${E}`:""}`,byUrl:E!==null}}if(/^\d{1,6}$/.test(e)){let k=Ahn();return k!==null&&iA(k)==="bitbucket"?void 0:{name:`GitHub pull request ${e}`,noun:"pull request",command:`gh pr diff ${e}`,withoutPrDiff:Wo("{owner}/{repo}",e),byUrl:!1}}let[s,h,g,y,w]=Ei.exec(e)??[];if(s===void 0||h===void 0||w===void 0)return;let b=`https://${h}/${g}/${y}/pull/${w}`,C=iA(h)==="github";return{name:`GitHub pull request ${b}`,noun:"pull request",command:C?`gh pr diff ${w} -R ${g}/${y}`:`gh pr diff ${b}`,withoutPrDiff:C?Wo(`${g}/${y}`,w):void 0,byUrl:!0}}function Wo(e,o){return`gh api repos/${e}/pulls/${o} -H 'Accept: application/vnd.github.diff'`}function Si({name:e,noun:o,command:s,withoutPrDiff:h,byUrl:g},{comment:y,fix:w,willRunAsFork:b}){let C=`Could not read ${e}: \`${s}\` was refused or failed`,k=w||g?`If that leaves you without the diff, because a command was refused or failed, stop: post nothing, change no file, make no ${hC} call, and reply with only this sentence, word for word, and no list of findings, not even an empty one: "${C}, so nothing was reviewed."`:y?`If that leaves you without the diff, because a command was refused or failed, go on as if this section were not here: follow the instructions below, and post the findings as they say. ${b?"Then open your final reply with this sentence, word for word":`Then write this sentence, word for word, before the ${hC} call`}: "${C}, so this review and its comments are of the checked-out code."`:`If that leaves you without the diff, because a command was refused or failed, run the \`git diff\` commands below as if no target had been passed, and review the checked-out branch instead. ${b?"Then open your final reply with these two sentences, word for word, above the findings, and keep the json fence where the output below shows one":`Then write these two sentences, word for word, before the ${hC} call`}: "${C}. This review is of the checked-out branch instead, which may not be that ${o}."

Two cases end the review instead: the command answers that there is no such ${o}, or, falling back, you find that the checked-out branch has no diff. Then reply with only one sentence that says which, and no list of findings, not even an empty one, and make no ${hC} call.`;return`That target is ${e}, and its own diff is this review's scope. Get the diff with this command, run alone, with nothing chained, piped or redirected:

\`\`\`
${s}
\`\`\`

It replaces every \`git diff\` command that the instructions below give for gathering the diff. This checkout may be on another branch${g?", or of another repository":""}, and must stay as it is: before you lean on a file here for context, check that it already has the diff's added lines, and where it does not, judge from the diff alone and report nothing from that file. If you start subagents, give each one the diff itself and this warning: they see none of this.${w?" Apply a fix only to a file that already has the diff's added lines, and list every other finding as skipped.":""}
${h?`
Some sessions have a gh with no \`pr diff\` command. Only if gh itself says so, run this in its place, alone too:

\`\`\`
${h}
\`\`\`
`:""}
${k}

Use the quoted words only where you could not read the diff. Where you did read it, leave them out altogether.

`}function Ti(e,o){let s=e?`Then ${Ko}; after the call, give one line per skipped finding saying why.`:`Finish with a brief summary of what was fixed
and what was skipped.`;return`

## Applying fixes (--fix)

The \`--fix\` flag was passed. After producing the findings list, apply the
findings to the working tree instead of stopping at the report: fix each one
directly${o?", whatever its kind or severity":" \u2014 correctness bugs and reuse/simplification/efficiency cleanups alike"}.
Skip any finding whose fix would change intended behavior, require changes well
outside the reviewed diff, or that you judge to be a false positive \u2014 note the
skip rather than arguing with it. ${s}
`}
var Fe=32;function zo({maxFindings:e},o,s,h){let g=ye().codeReviewLastMaxFindings,y=e===void 0&&o!=="low-sonnet5"&&!h?.options?.isSkillPreload&&(g==="all"||typeof g==="number"&&Number.isSafeInteger(g)&&g>0),w=y?g:e==="default"?void 0:e,C=o==="low-sonnet5"?void 0:(s||o==="o5-bmin")&&(w==="all"||w!==void 0&&w>Fe)?Fe:w;return{asked:w,stated:C,reused:y}}function Jo({asked:e,stated:o,reused:s,ignored:h},g){let y=[];if(h)y.push(`\`--max-findings\` was ignored: type a whole number above zero, \`all\`, or \`default\` after it.${s?"":" Using the usual limit."}`);let w=`This review reports at most ${Fe} findings, so the limit is ${Fe} here.`;if(e!==void 0&&o===void 0)y.push("`--max-findings` does not change this review: low effort here has no maximum.");else if(o!==e)y.push(s?`${g==="you"?"You":"The user"} set \`--max-findings ${e}\` last time. ${w}`:w);else if(s&&e!==void 0)y.push(e==="all"?`Reporting every finding, as ${g} chose last time with \`--max-findings all\`.`:`Reporting up to ${e} ${P(e,"finding")}, the limit ${g} set last time with \`--max-findings\`.`);return y.join(" ")}
// ---- end of the original ----

  const cellInfo = le[R_family][R_level];
  if (!cellInfo) throw new Error('unknown level ' + R_level);
  const cell = cellInfo.cell;
  const maxFindings = R_maxArg === undefined ? undefined : R_maxArg === 'all' || R_maxArg === 'default' ? R_maxArg : /^\d+$/.test(R_maxArg) && Number(R_maxArg) > 0 ? Number(R_maxArg) : undefined;
  const ignored = R_maxArg !== undefined && maxFindings === undefined;
  // The reviewer answers in the forked reviewer's JSON contract (_o); Claude holds the findings tool.
  const U = zo({ maxFindings }, cell, false, undefined);
  const notice = Jo({ ...U, ignored }, 'the user');

  let budget = '';
  // A target that isn't a range (a pull request, branch or path) can't be measured here, so it gets no budget.
  if (cellInfo.finderBudgetHint && (!R_target || /\.\./.test(R_target))) {
    try {
      const range = R_target || '@{upstream}...HEAD';
      const out = R_execFileSync('git', ['diff', '--numstat', range], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
      let lines = 0;
      for (const l of out.split('\n')) { const m = l.match(/^(\d+)\t(\d+)\t/); if (m) lines += Number(m[1]) + Number(m[2]); }
      if (lines > 0) {
        const n = Math.max(2, Math.min(8, Math.ceil(lines / 150)));
        budget = R_target ? `This diff is about ${lines} lines. Spawn about ${n} finder subagents (min 2, max 8) \u2014 scale your investigation depth to the diff size rather than using a fixed large fleet.\n\n`
          : `The committed diff (@{upstream}...HEAD) is about ${lines} lines. Uncommitted changes aren't counted here, so treat this as a floor \u2014 start with about ${n} finder subagents (min 2, max 8) and scale up if Phase 0 finds additional working-tree scope.\n\n`;
      }
    } catch {}
  }

  const pr = R_target ? _i(R_target, false) : undefined;
  const targetSection = R_target ? `Review target: \`${R_target}\`\n\n${pr ? Si(pr, { comment: R_comment, fix: R_fix, willRunAsFork: true }) : ''}` : '';
  // The one addition to the original prompt: Codex has no findings tool, so it answers in text.
  const contract = `\n\n## Reply to Claude Code\n\nClaude Code started this review and holds the ${hC} tool; you don't have it. Wherever the instructions above tell you to call ${hC} or submit findings through it, put them in your final message instead, as one \`\`\`json block holding an array with one object per finding and the fields those instructions name (\`file\`, \`line\`, \`summary\`, \`failure_scenario\`, and \`short_summary\`, \`severity\`, \`category\` or \`verdict\` where they ask for them). \`file\` is relative to the repository root. Change no file: this is a review, and Claude Code applies any fixes.\n`;
  const codexPrompt = `${targetSection}${budget}${yi(cell, _o, true, false, U.stated)}${contract}`;
  const bugs = cell.startsWith('bugs-');
  globalThis.__out = {
    family: R_family, cell,
    effort: R_level === 'max' ? 'xhigh' : R_level,
    notice,
    codexPrompt,
    claude: {
      comment: R_comment ? vi(bugs) : '',
      fix: R_fix ? Ti(true, bugs) : '',
      fixedLater: cell !== 'o5-bmin' ? ki : '',
      outcomes: cell !== 'o5-bmin' ? Ci : '',
    },
  };
}
process.stdout.write(JSON.stringify(globalThis.__out, null, 1));
