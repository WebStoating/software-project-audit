# Writing the report content

You write `audit/raw/report/content.json`. It holds **words only**. The renderer computes every number, count, outcome, readiness value, table and chart from the audit artifacts (`audit/raw/report/facts.json` shows them), so never type a figure the facts don't contain, and never restate a table.

The schema is `assets/content.schema.json`. `build` rejects text longer than the page can hold, IDs that aren't in `FINDINGS.json`, and a blocker list that leaves out a P0 finding.

If content can't fit on one page, it goes over several pages. Write every item the reader needs, and don't merge or drop items to save space: when a page built from a list spills over, `build` shares the items out over more pages, titled "(1 of 2)", "(2 of 2)". Closing lines (a takeaway, a note, a closing band) go on the last of them. Only a page that is one block of text, or already one item per page, has to be shortened.

## Who it is for and how it reads

The PDF is a summary for decision makers: a client, a manager, an investor. They read it on their own, without a presenter, so each page has to make its own point. The full evidence stays in `AUDIT_REPORT.md`, `FINDINGS.json` and `REMEDIATION_PLAN.md`; the PDF points there.

- **Lead with the decision.** The verdict comes on page 4, before any detail. Every later page backs it up.
- **One message per page.** The title of a page is its conclusion, not its topic. Write "Tests exist but nothing enforces them", not "Testing".
- **Plain language.** Describe what can go wrong and who it affects ("anyone can register as an admin and read every customer's billing data"), not the mechanism ("missing RBAC check in the POST handler"). Use no jargon a non-engineer would need to look up, and no file paths or code.
- **Evidence-linked.** Every risk you name maps to a validated `AUD-` finding; cite the ID in the text or in a `findings` list. Don't add a risk, strength or number that isn't in the audit. A scanner hit that didn't become a finding doesn't appear.
- **Balanced.** Name the real strengths: what works and should be kept. The audit's domain assessments and conclusions are the source.
- **Proportionate.** Don't exaggerate impact; keep the audit's severity and confidence. When the audit could only infer something, say "likely", or leave it out.
- **Small, concrete fixes.** Recommend the smallest change that removes the risk, in the order it should happen. Don't propose rewrites or technology swaps that the audit didn't justify.
- **Limits up front.** The renderer prints the audit's limits on the scope page. Don't contradict them: no "production-ready", "secure" or "compliant" claims from a repository review.
- **No secrets, personal data or source code** in any field.
- Sentence case, no trailing period in a headline, no exclamation marks, no emoji.

## Page by page

| Page | Fields you write | What makes it good |
|---|---|---|
| Cover | `cover.title`, `cover.subtitle`, optional `project_name`, `client` | Title: "<Project> audit summary". Subtitle: what was reviewed and why, in one line. `project_name` defaults to the folder name, so set it when the product has a better name. Set `client` only if the user gave you one. |
| What we did | `scope.summary` | One or two sentences on what was reviewed and how: the parts of the system, the workflows traced, whether the tests ran. The stat callouts and the limits line are computed. |
| Contents | none | Computed. |
| Verdict | `verdict.headline`, `verdict.points` (1–3) | The headline is the answer to "can we go ahead?" for the audit's goal, and agrees with the readiness decision shown above it. The points give the reason (cite the P0 IDs), how big the fix is, and the condition for a stronger verdict. |
| At a glance | `glance` (0–4 label/value rows) | Goal, stage, stack, readiness, findings, priorities and tests are already there. Add only what helps a reader size the project quickly: the top risk (with its ID), whether it can be rebuilt from source, the hosting model. |
| Main blockers | `blockers` (P0 and P1 findings, 4 per page or fewer if they don't fit, up to 12, or one per P0 finding when there are more) | **Every P0 finding must be here.** Then add the P1 findings that matter most, up to 12 cards in all. Each card has a short headline that names the risk and 1–2 sentences on what can happen and to whom. The ID, severity and priority label are computed. |
| Structural issues and strengths | `assessment.issues` (1–2), `assessment.strengths` (1–6), `assessment.takeaway` | Issues are cross-cutting causes behind several findings (no source of truth for the schema, no quality gate in CI), not repeats of the blocker cards. Strengths are short noun phrases. The takeaway is the "so what" in one sentence. |
| Coverage by domain | optional `domains` (`D01`…`D11` → one line each) | Comment on the domains a reader should notice: weak ones, and notably strong ones. Leave the others empty. |
| OWASP and CWE | optional `security_takeaway` | One sentence: which categories fail, and which findings they come from. Computed tiles show the rest. |
| Critical workflows | optional `workflows` (`name` exactly as in `AUDIT_COVERAGE.json`, optional short `label`, `comment`), optional `workflow_takeaway` | One line per workflow: what breaks, or that it holds up. |
| Testing confidence | `testing.headline`, `testing.text` | Keep three things apart: tests present, tests executed (and their result), tests enforced in CI. Say plainly if the tests weren't run. |
| Recommendation | `roadmap.headline`, `roadmap.steps` (2–6), optional `roadmap.note` | A numbered sequence: what to do first, then next. Each step is a title (an imperative verb phrase) with one sentence and the IDs it closes. The note says what has to happen before the goal date. |
| Remediation by priority | none | Computed from priorities and effort. |
| Next steps | `next_steps.actions` (1–5), optional `next_steps.decisions` (0–5), optional `next_steps.closing` | Actions are concrete and owned ("Fix AUD-001 and AUD-002 this week…"). Decisions are open questions for the reader, taken from the audit's open questions. The closing line ends on what the reader can expect. |
| About this audit, findings register | none | Computed. There is no closing "thank you" page. |

## Example

```json
{
  "project_name": "Billing Portal",
  "cover": {"title": "Billing Portal audit summary",
            "subtitle": "A repository review of the billing portal ahead of its MVP launch: security, data, delivery and operations."},
  "scope": {"summary": "We reviewed the web app and API at source level, traced four critical workflows end to end and ran the unit tests on the developer's machine."},
  "verdict": {"headline": "Not ready for the MVP launch yet",
              "points": ["Two P0 findings let a user take over the platform or forge payment events (AUD-001, AUD-002).",
                         "Both are small, targeted fixes; neither needs a redesign."]},
  "glance": [{"label": "Top risk", "value": "Self-assigned admin role at sign-up (AUD-001)"}],
  "blockers": [{"finding": "AUD-001", "headline": "Users choose their own role",
                "text": "The server stores the role the sign-up form sends, so anyone can register as an admin and read or change every customer's billing data."}],
  "assessment": {"issues": [{"headline": "Nothing stops a broken build reaching production",
                             "text": "The pipeline deploys on every merge without running the tests, so regressions ship unnoticed.",
                             "findings": ["AUD-005"]}],
                 "strengths": ["Clear separation between the web app and the API"],
                 "takeaway": "The foundations are sound. Close the two P0 findings first, then put the tests in CI."},
  "testing": {"headline": "Tests exist and mostly pass, but nothing enforces them",
              "text": "214 tests passed and 3 failed on the developer's machine. The pipeline never runs them."},
  "roadmap": {"headline": "Fix the blockers, then make it safe to change",
              "steps": [{"title": "Close the P0 findings", "text": "Assign roles on the server and verify webhook signatures.", "findings": ["AUD-001", "AUD-002"]},
                        {"title": "Gate deploys on tests", "text": "Run tests and lint in CI before any deploy.", "findings": ["AUD-005"]}]},
  "next_steps": {"actions": ["Fix AUD-001 and AUD-002 this week and check whether any account already has elevated rights."]}
}
```
