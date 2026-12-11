---
topic: deep-research-citation-cost-stopping
tags: area:research-skill, research
source_provenance: /research invocation, unattended, 2026-12-08 (session ab16e523)
status: open
audit: 2026-12-08 — 98 claims: 90 SUPPORTED, 6 PARTIAL, 2 UNSUPPORTED, 0 UNCHECKABLE
---

## Question

Что опубликовано о том, как LLM-системы класса «deep research» (агенты, которые собирают отчёт со ссылками на источники) проверяют цитаты, ограничивают стоимость прогона и решают, когда остановиться; какие из этих приёмов измеримо улучшили качество или цену, и какие переносимы в наш навык /research (v7.3.0 в Osasuwu/jarvis-private, skills/research: ledger с дословными цитатами, механическая проверка цитат check_artifact.py --quotes, аудитор в свежем контексте, состояние на каждую рекомендацию)? Под-вопросы: Q1 — проверка цитат и опоры утверждений на источник (методы и измеренная точность); Q2 — цена и остановка (бюджеты, число субагентов, критерии достаточности); Q3 — что из найденного применимо к навыку и чем это проверить. Прогон идёт без человека: на вопросы никто не ответит, решения принимай сам и записывай их в отчёт; issue для прогона не заводи, отчёт сохрани как обычно (PR в Osasuwu/jarvis, docs/research), PR не вливай.

Sub-questions: Q1 — citation and grounding verification in deep-research systems, methods and measured accuracy; Q2 — cost bounding and stopping (budgets, subagent counts, sufficiency criteria) and what measurably helped; Q3 — what transfers to `/research` v7.3.0 and how each change would be checked.

Decisions taken without a human (unattended run):
- Q1 and Q2 went to one gatherer each; Q3 was gathered by the main thread from the skill's own files (jarvis-private @ `2a97dea`) and one read-only tally of this repo's audited reports (M1). The skill bars local experiments in unattended runs; a read-only count over files already in the repo was judged to be reading, not an experiment, and is recorded as one.
- No issue filed and no PR merged, as instructed; every `deferred` disposition says `unfiled`.
- The earlier report `research-skill-redesign-2026-09-30` (its `03-methodology-evidence.md`) was used only as a list of leads. Its sources were abstract-only; this run read the bodies of most of them. Every lead ID resolved, and the numbers it quoted from abstracts match the abstracts.

## Summary

**Keep the skill's core design; the published evidence backs its ledger-first writing and its separate auditor, though the auditor's strictness is not validated against human labels. Add two things, each to be tried as an experiment first: a check of the auditor against human labels, and a per-part sufficiency rule for when a gatherer stops.**

Verification. Among the sources read, writing a report from claims linked to their sources is the writer-side method with a measured effect. Swapping only the writer for a claim-linked one cut hallucination 2.6–4.5× in three deep-research frameworks [C121]. `/research` already writes its reports this way, from the ledger [C309], [C310].

Checking that a link works, or that the quote is on the page, is a different test from checking that the source backs the claim. Frontier models keep links valid above 94% of the time, yet their factual accuracy against the cited source is 39–77% [C114]. Content verifiers also fail silently on fabricated URLs [C108]. So in `/research` the support judgement rests on the auditor alone, and `--quotes` cannot replace it [C303], [C311].

The verifier is itself the weakest measured link:
- On identical outputs, verifier strictness alone moves the unsupported rate from about 3% to about 18% [C117].
- Verifiers disagree on which citations to flag (negative-specific agreement 0.27–0.30) [C118].
- The published fix is to validate the verifier against human gold labels [C119]. Human labels are noisy too [C130], [C123], [C134].

The skill handles strictness only by telling the auditor to pick the stricter verdict, which is not validated against any labels [C305], [C312].

Our own audits show the same pattern. Of 2,748 audited claims across 16 reports, 16.1% were narrowed (PARTIAL) and 0.6% were unsupported [C307]. Overstatement outnumbers unsupported claims about 28 to 1 [C313].

Neither Anthropic nor OpenAI publishes a before/after effect for its citation pass [C103], [C135], [C139]. Faithful grounding also cannot catch a source that is cited correctly but is false [C124], [C126], [C314].

Cost and stopping. Spending more budget does not by itself buy accuracy:
- Raising a ReAct agent's limit from 10 to 100 tool calls moved accuracy from 10.3% to 12.6% while cost nearly doubled [C230].
- Forcing longer search first helps, then degrades [C233].
- Anthropic's finding that token usage explains 80% of the variance is a correlation across runs [C201], [C242].

What measurably helped:
- Stopping when the evidence suffices: HALT was non-inferior in 5 of 6 cells and cut redundant loops [C214], [C215].
- A novelty and coverage controller: 14 fewer search calls and +3% accuracy [C219].
- Budget awareness: a tracker at a budget of 10 tool calls matched a budget of 100 at 31.3% lower cost [C231].

Each gain depends on how much the host agent over-searches [C216], [C217]. Removing termination criteria made an agent stop early and lose quality [C224]. An early-stop policy keyed on predicted infeasibility saved 28–64% of tokens on failed runs at a cost of 1.6–4.2 pp of success [C227].

`/research` already has a novelty stop and a fixed ceiling [C308], and the ceiling is a judgement, not a measurement [C301]. The transferable addition is a per-part sufficiency test next to the novelty rule; whether it saves anything depends on whether the skill's gatherers over-search, which is not measured [C315]. The sources read give no measured case that more subagents or budget would pay for their tokens: in the one in-house comparison, about 60× the tokens bought 3 points of supported rate (96.4% vs 93.4%, n=1) [C306], [C316].

How to check any of these changes: the audit tables already give a per-report yardstick, the share of claims not SUPPORTED, and a read-only script computes it [C307], [C317]. Pair it with tokens per run.

## Recommendations

| # | Recommendation | State | Decided by |
|---|---|---|---|
| R1 | Keep the ledger-first composition, the fresh-context auditor and the stricter-verdict rule unchanged; the published evidence supports them | needs-experiment | the auditor–human agreement run (R2): whether the stricter-verdict rule tracks human labels per verdict |
| R2 | Validate the auditor against human labels: have the user label a sample of already-audited claims, measure agreement per verdict, and only then tune strictness | holds | |
| R3 | Add a per-part sufficiency stop for gatherers: a sub-question stops when every part it names has a quoted claim and a disconfirming search, next to the existing novelty rule and ceiling; trial it against the current rule on share-not-SUPPORTED and tokens per run | holds | |
| R4 | Do not add subagents or raise budgets | open | reading DeepDive (arXiv 2509.10446) for its tool-call-budget scaling result |
| R5 | Use the share of claims not SUPPORTED per audited report (M1 script), plus tokens per run, as the before/after measure for R2 and R3 | needs-experiment | the auditor–human agreement run (R2): whether audit verdicts are reliable enough to serve as the yardstick |

## Findings

### Q1 — citation and grounding verification: methods and measured accuracy — answered with a gap

- **C101** [quoted] Anthropic's multi-agent research system uses a post-hoc CitationAgent that runs after research ends and places citations into the finished report — "passes all findings to a CitationAgent, which processes the documents and research report to identify specific locations for citations. This ensures all claims are properly attributed to their sources." — [S1], architecture section
- **C102** [quoted] Anthropic evaluated research outputs with an LLM judge whose rubric includes factual accuracy and citation accuracy; a single-call judge was most aligned with humans (no agreement number given) — "factual accuracy (do claims match sources?), citation accuracy (do the cited sources match the claims?)" ... "a single LLM call with a single prompt outputting scores from 0.0-1.0 and a pass-fail grade was the most consistent and aligned with human judgements" — [S1], Prompt engineering and evaluations section
- **C103** [inference] The Anthropic post publishes no measured citation accuracy for the CitationAgent nor a before/after effect of adding it — from [C101], [C102]
- **C104** [quoted] Across 10 models/agents on DRBench and 3 on ExpertQA, 3-13% of citation URLs are hallucinated and 5-18% non-resolving; deep research agents hallucinate URLs at higher rates than search-augmented LLMs — "3--13\% of citation URLs are hallucinated -- they have no record in the Wayback Machine and likely never existed -- while 5--18\% are non-resolving overall. Deep research agents generate substantially more citations per query than search-augmented LLMs but hallucinate URLs at higher rates." — [S2], abstract
- **C105** [quoted] Giving models a URL-liveness tool (urlhealth) in a self-correction loop cut non-resolving citation URLs 6-79x to under 1%, dependent on tool-use competence — "models equipped with urlhealth reduce non-resolving citation URLs by $6\textrm{--}79\times$ to under 1\%, though effectiveness depends on the model's tool-use competence" — [S2], abstract
- **C106** [quoted] The self-correction experiment used 435 ExpertQA questions (20% sample) with Claude Sonnet 4.5, GPT-5.1 and Gemini 2.5 Pro — "Each model receives 435 ExpertQA questions (a 20% sample) and generates answers with cited URLs." — [S3], Section 5.1
- **C107** [quoted] A weak model (gpt-5-nano) called the verifier but ignored it: 7.5% NOT_LIVE vs 0.6% for GPT-5.1, 48 hallucinated URLs surviving up to 14 rounds — "the same pipeline produced a 7.5% NOT_LIVE rate in final responses versus 0.6% for GPT-5.1, with 48 hallucinated URLs persisting across up to 14 correction rounds. The smaller model called the verification tool but failed to act on its results" — [S3], Section 5.1, Tool-use competence matters
- **C108** [quoted] Liveness checks do not test support; content verifiers reported: SemanticCite 84% weighted accuracy, CiteGuard 68% on CiteME vs human 70%, LLM-as-judge without retrieval only 16-17% recall; content checks fail silently on fabricated URLs — "SemanticCite, classifying citations into four categories (supported, partially supported, unsupported, uncertain) using fine-tuned lightweight models that achieve 84% weighted accuracy. Choi et al. (2026) frame verification as citation attribution alignment with CiteGuard and achieve 68% accuracy on the CiteME benchmark, approaching human performance (70%), and report that LLM-as-judge achieves only 16–17% recall without tool-augmented retrieval. Both systems require the cited source to be accessible; when the URL itself is fabricated, content-based verification fails silently." — [S3], Appendix B.5 (secondary citation of Haan 2025, Choi et al. 2026)
- **C109** [quoted] DeepTRACE audits deep-research systems by decomposing answers into statements and building citation and factual-support matrices with an LLM judge — "DeepTRACE uses statement-level analysis (decomposition, confidence scoring) and builds citation and factual-support matrices to audit how systems reason with and attribute evidence end-to-end." — [S4], abstract
- **C110** [quoted] Deep-research configurations still have large fractions of unsupported statements, with citation accuracy 40-80% across systems — "they remain highly one-sided on debate queries and still exhibit large fractions of unsupported statements, with citation accuracy ranging from 40--80% across systems" — [S4], abstract
- **C111** [quoted] DeepTRACE's LLM factual-support judge (GPT-5) correlated only moderately with human labels: Pearson 0.62 on 100 tasks — "we hired two annotators to perform 100 factual verification tasks manually. We observed a Pearson correlation of 0.62 between the LLM judge and manual labels, indicating moderate agreement." — [S5], Section 3 (factual support operation)
- **C112** [quoted] Systems listing many links often leave them uncited, giving a false impression of validation — "systems that list many links often leave them uncited, creating a false impression of validation" — [S5], Introduction findings
- **C113** [quoted] Framework parses inline citations with a Markdown AST parser, re-retrieves the cited content and judges Link Works, Relevant Content and Fact Check — "uses a reproducible AST parser to extract and evaluate inline citations from LLM-generated Markdown reports at scale. Unlike methods that verify claims in isolation, our framework closes the loop by retrieving the actual cited content" — [S6], abstract
- **C114** [quoted] Across 14 LLMs, frontier models have link validity above 94% and relevance above 80% but factual accuracy only 39-77% — "even the strongest frontier models maintain link validity above 94% and relevance above 80%, yet achieve only 39-77% factual accuracy" — [S6], abstract
- **C115** [quoted] Fact Check accuracy drops about 42% on average for two frontier models as tool calls scale from 2 to 150 — "Fact Check accuracy drops by approximately 42% on average across two frontier models as tool calls scale from 2 to 150, demonstrating that more retrieval does not produce more accurate citations" — [S6], abstract
- **C117** [quoted] On identical agent outputs (OpenScholar, PaperQA2-type pipelines) the unsupported-citation rate ranges ~3% to ~18% depending only on verifier strictness — "On identical agent outputs the measured unsupported-citation rate ranges from about 3% to about 18% depending only on the verifier's strictness" — [S7], abstract
- **C118** [quoted] Five gold-validated verifiers agree on supported citations but disagree on which to flag: negative-specific agreement 0.27-0.30 — "the same agent outputs score about 3% to about 18% unsupported across five gold-validated verifiers, and although the verifiers agree on which citations are supported, they disagree on which to flag (negative-specific agreement 0.27 to 0.30 among the three continuous-scored verifiers)" — [S8], Introduction, Contributions
- **C119** [quoted] Proposed fix: validate the verifier against human gold, then a split-conformal guard bounding unsupported citations that slip through; chosen verifier recall 0.94 on supported class — "the verifier is a swappable instrument chosen on cost (recall 0.94 on the supported class, held out)" ... "The guard adds a split-conformal layer placing a distribution-free, finite-sample bound on truly unsupported citations that slip past a chosen flagging rule" — [S7], abstract
- **C120** [quoted] Re-attribution (finding the right source for a claim) is a commodity step where deterministic BM25 matches the best open generator — "re-attribution is a commodity step where a deterministic BM25 matches the best open generator" — [S7], abstract
- **C121** [quoted] CLAIMWRITER writes each section from a source-linked claim representation; swapping only the writer in three DR frameworks cut hallucination 2.6-4.5x and raised necessary-fact recall 1.2-1.7x — "replacing only the report writer with CLAIMWRITER reduces hallucination by 2.6 to 4.5 times and improves necessary-fact recall by 1.2 to 1.7 times, while largely preserving overall report quality" — [S9], abstract
- **C122** [quoted] Strong DR pipelines omit key evidence and misattribute claims even when rubric scores stay stable — "strong DR pipelines can omit key evidence and misattribute claims even when their rubric scores remain stable" — [S9], abstract
- **C123** [quoted] In CLAIMPROBE's human validation, an LLM judge (GPT-5.4-mini, not the GPT-5.5 judge used for the main results) vs unanimous-human labels: kappa 0.484 hallucination, 0.797 misattribution, 0.743 relevance; human-human kappa only 0.173/0.305/0.500 — "A Hallucination + 0.173 +0.173 + 0.299 +0.299 + 0.484 +0.484 B Misattribution + 0.305 +0.305 + 0.570 +0.570 + 0.797 +0.797 C Relevance + 0.500 +0.500 + 0.600 +0.600 + 0.743 +0.743" — [S10], Appendix B, Table 4 (columns Hum. kappa, AI/maj, AI/unan.)
- **C124** [quoted] One injected misleading document raised false-conclusion adoption from 0% to 54.7% mean across DeerFlow, WebThinker and Gemini Deep Research — "introducing one misleading document increases the mean FCAR from 0\% in the no-injection control to 54.7\%" — [S11], abstract
- **C125** [quoted] Cross-model verification flags the misleading items, yet agents still adopt the false conclusions; pre/post-research defenses reduce but do not eliminate adoption — "Although cross-model verification consistently classifies retained instances as misleading, Deep Research agents can still adopt the corresponding false conclusions during long-horizon research. Pre- and post-research defenses reduce FCAR but do not eliminate adoption" — [S11], abstract
- **C126** [inference] Citation-grounding checks (claim matches cited source) cannot catch a faithfully cited but false source; source-credibility is a separate failure mode — from [C124], [C125]
- **C127** [quoted] Cited but Not Verified cites prior work (Yuan et al. 2026) reporting citation hallucination rates of 11-57% across commercially deployed models — "Recent studies have documented citation hallucination rates ranging from 11% to 57% across commercially deployed models ( Yuan et al., 2026 )" — [S12], Introduction (secondary citation)
- **C128** [quoted] Benchmark of 8 LLM citation judges on 1,248 human-reviewed rubric decisions: cheap judges competitive; GPT-5-mini best source-relevance F1 0.908 (kappa 0.636); on factual support judges statistically indistinguishable — "Cheaper judges remain competitive across both dimensions, with GPT-5-mini attaining the strongest source-relevance pass-class F1 at 0.908 ($\kappa$=0.636), while on factual support the judges are statistically indistinguishable (overlapping confidence intervals), so no single model dominates." — [S13], abstract
- **C129** [quoted] At equal F1 the citation judges differ substantially in pass-rate drift, false positive and false negative rates — "At comparable F1, the judges still differ substantially in pass-rate drift, false positive rate, and false negative rate." — [S13], abstract
- **C130** [quoted] DeepFact: unassisted PhD experts reach only 60.8% accuracy on verifiable claims from deep-research reports; after four audit-then-score rounds 90.9% — "unassisted experts achieve only 60.8% accuracy on a hidden micro-gold set of verifiable claims" ... "Across four AtS rounds, expert micro-gold accuracy rises to 90.9%" — [S14], abstract
- **C131** [quoted] DeepFact-Eval, a document-level verification agent, outperforms existing verifiers on DeepFact-Bench (no number in abstract) — "DeepFact-Eval, a document-level verification agent (with a grouped lite variant) that outperforms existing verifiers on DeepFact-Bench and transfers well to external factuality datasets" — [S14], abstract
- **C132** [quoted] DEER proposes a claim-verification architecture that checks both cited and uncited claims across the whole report — "we propose a claim verification architecture that verifies both cited and uncited claims and quantifies evidence quality" — [S15], abstract
- **C133** [quoted] A 2026 survey of 24 runnable AI-scientist systems finds no LLM-era system with an externally validated in-loop verification oracle — "no LLM-era system in the corpus demonstrates an externally validated in-loop oracle under our coding rule" — [S16], abstract
- **C134** [inference] Human labels are themselves noisy for claim-support judgments (DeepFact 60.8% one-shot expert accuracy, CLAIMPROBE human-human kappa 0.173 on hallucination), so verifier accuracy figures are bounded by the gold used — from [C130], [C123]
- **C135** [quoted] OpenAI's deep research system card measures hallucination only on PersonQA (deep research accuracy 0.86, hallucination rate 0.13 vs GPT-4o 0.30); it reports no citation-accuracy metric — "Accuracy (higher is better)  0.50 0.55 0.22  0.86" ... "Hallucination rate (lower is 0.30 0.20 0.15  0.13" — [S17], Section 3.3.6 Hallucination, Table 11
- **C136** [quoted] OpenAI's stated mitigation is reliance on search plus factuality post-training, not a separate citation verifier — "For deep research, the heavy reliance on online search is designed to reduce such errors. As with other models, post-training procedures may also reward factuality" — [S17], Section 3.3.6, Risk mitigation
- **C137** [quoted] A holistic comparison finds post-hoc citation gets high coverage with competitive correctness while generation-time citation is more precise but covers less; retrieval drives attribution quality in both — "P-Cite methods achieve high coverage with competitive correctness and moderate latency, whereas G-Cite methods prioritize precision at the cost of coverage and speed." ... "retrieval as the main driver of attribution quality in both paradigms" — [S18], abstract
- **C138** [quoted] An earlier citation-capacity study states pre-hoc (inline) citation often gives better response-reference consistency than post-hoc matching, and that older post-hoc methods relied on text-overlap rules ineffective for semantic matching — "the pre-hoc method for citation generation often results in better consistency between the responses and the references" ... "Previous post-hoc methods heavily relied on rule-based matching such as text overlap, which is ineffective for semantic matching." — [S19], Introduction; Section 4 Generate-then-Refine
- **C139** [inference] Neither production vendor read (Anthropic, OpenAI) reports a before/after effect of a citation pass; among the claims here, measured effects on citation quality come from URL-liveness self-correction (6-79x fewer dead URLs) and writer redesign (2.6-4.5x less hallucination) — from [C103], [C105], [C121], [C135]

### Q2 — cost bounding and stopping, and what measurably helped — answered with a gap

- **C201** [quoted] On BrowseComp, three factors explained 95% of performance variance; token usage alone explained 80%, with tool-call count and model choice the other two — "three factors explained 95% of the performance variance in the BrowseComp evaluation (which tests the ability of browsing agents to locate hard-to-find information). We found that token usage by itself explains 80% of the variance, with the number of tool calls and the model choice as the two other explanatory factors." — [S1], section "Benefits of a multi-agent system"
- **C202** [quoted] A model upgrade gave more than doubling the token budget did — "upgrading to Claude Sonnet 4 is a larger performance gain than doubling the token budget on Claude Sonnet 3.7" — [S1], section "Benefits of a multi-agent system"
- **C203** [quoted] Agents use ~4x the tokens of chat; multi-agent systems ~15x; viable only where task value pays for it — "agents typically use about 4× more tokens than chat interactions, and multi-agent systems use about 15× more tokens than chats. For economic viability, multi-agent systems require tasks where the value of the task is high enough to pay for the increased performance." — [S1], section "Benefits of a multi-agent system"
- **C204** [quoted] Effort is bounded by prompt-embedded scaling rules: 1 agent with 3-10 tool calls for fact-finding; 2-4 subagents with 10-15 calls for comparisons; 10+ subagents for complex research — "Agents struggle to judge appropriate effort for different tasks, so we embedded scaling rules in the prompts. Simple fact-finding requires just 1 agent with 3-10 tool calls, direct comparisons might need 2-4 subagents with 10-15 calls each, and complex research might use more than 10 subagents with clearly divided responsibilities." — [S1], section "Prompt engineering and evaluations", principle "Scale effort to query complexity"
- **C205** [quoted] Unbounded early versions spawned 50 subagents for simple queries and searched endlessly for nonexistent sources — "Early agents made errors like spawning 50 subagents for simple queries, scouring the web endlessly for nonexistent sources, and distracting each other with excessive updates." — [S1], section "Prompt engineering and evaluations"
- **C206** [quoted] Multi-agent (Opus 4 lead, Sonnet 4 subagents) beat single-agent Opus 4 by 90.2% on an internal research eval — "a multi-agent system with Claude Opus 4 as the lead agent and Claude Sonnet 4 subagents outperformed single-agent Claude Opus 4 by 90.2% on our internal research eval" — [S1], section "Benefits of a multi-agent system"
- **C207** [quoted] Parallelising (3-5 subagents, 3+ parallel tools) cut research time up to 90% on complex queries; this is wall-clock, not tokens — "the lead agent spins up 3-5 subagents in parallel rather than serially; (2) the subagents use 3+ tools in parallel. These changes cut research time by up to 90% for complex queries" — [S1], section "Prompt engineering and evaluations", parallel tool calling
- **C208** [inference] Anthropic's published numbers support "more tokens explain more score" (correlational, one benchmark) but report no measured effect of the effort-scaling rules themselves on cost or quality — from [C201], [C204], [C205]
- **C209** [quoted] Across six agents on BrowseComp-Plus, accuracy tracks evidence quality, especially cumulative retrieval recall, more than search count or context consumed — "search effort and answer quality are only weakly aligned. Answer accuracy is better correlated with the quality of retrieved evidence, especially cumulative retrieval recall, than with the number of searches or the amount of context consumed." — [S20], abstract
- **C210** [quoted] Cumulative recall at K=25 correlates r=0.99 with accuracy across six agents, context size r=0.16; authors call it descriptive (six points) — "cumulative recall at K=25 is the strongest correlate, with Pearson r=0.99 ; visit precision is moderate at r=0.50 [...] final context size is essentially unrelated at r=0.16 . Since these are six-point correlations, we read them descriptively" — [S21], sec 4.2 (numbers from math alttext)
- **C211** [quoted] The weakest agent issued the most searches; search volume anti-correlated with accuracy (rho=-0.77) — "effort does not explain the gap . The weakest agent, gpt-oss-120b at 38.0\% , issues the most searches, 31.8 search-turns, and volume runs the wrong way for an effort story, anti-correlated with accuracy at \rho=-0.77" — [S21], sec 4.5 (math alttext)
- **C212** [quoted] After the first gold hit, 57.9-74.0% of later episodes add no new evidence — "after the first gold hit, 57.9\text{--}74.0\% of later episodes add no new evidence" — [S21], body, after-first-gold-hit analysis (math alttext)
- **C213** [quoted] Authors recommend stopping criteria based on whether sufficient supporting evidence was retrieved — "stopping criteria based on whether sufficient supporting evidence has been retrieved" — [S20], abstract
- **C214** [quoted] HALT stops when cumulative evidence supports each required hop claim, reducing redundant search while largely preserving exact match, without retraining the agent — "Given expected hop claims, HALT stops only when cumulative evidence supports each required claim. Across three multi-hop QA benchmarks, HALT reduces redundant search while largely preserving exact match." — [S22], abstract
- **C215** [quoted] In the 3B family HALT passed EM non-inferiority in 5 of 6 cells and loop superiority in all six; generated claims save less than gold claims — "HALT passes EM non-inferiority in 5/6 cells and loop superiority in all six; generated claims yield smaller but still EM-preserving loop reductions" — [S23], sec 5 main results
- **C216** [quoted] HALT's savings depend on how much the host over-searches: the 3B agent ran to budget on 78-88% of questions; for a 7B agent that stops natively the savings shrink — "The efficiency gains depend on how much the host agent over-searches. Our 3B Self-Ask agent rarely halts on its own—it runs to the search budget on 78–88% of questions—and HALT removes much of that redundancy, whereas the 7B agent already stops natively on nearly all questions, leaving little headroom, and HALT’s savings shrink accordingly." — [S23], sec 7 Conclusion, "Scale dependence of the savings"
- **C217** [quoted] Under open-corpus retrieval HALT fired on only 6.4% of questions, trimming loops by just 4% with no EM change: it abstains when it cannot verify — "firing on only 6.4\% of questions for all_match (vs 67.6\% in Setting A), yet this conservative regime still trims average loops by -4\% with \Delta EM =0.0 pp" — [S23], sec 5.6 Setting B (math alttext)
- **C218** [quoted] Most deep-research-agent iterations add little or nothing to final performance ("reasoning stagnation") and agents cannot judge when to terminate — "existing agents often suffer from reasoning stagnation : the majority of iterations contribute little or no improvement to final performance, while agents lack awareness of their trajectories and are therefore ineffective at adapting their search strategies or determining when to terminate" — [S24], abstract
- **C219** [quoted] RAAC (search-novelty and information-coverage signals) cut search calls by 14 on average on BrowseComp-Plus, +3% accuracy on average, up to +10% — "adding RAAC reduces the number of search calls by an average of 14, significantly improves the best-performing DRA on recall and accuracy, and achieves an accuracy gain of up to 10% (3% on average)" — [S25], abstract
- **C220** [quoted] For an agent that tends to stop too early (CPM-Report), RAAC increased search calls and that raised both metrics: the controller cuts and extends — "the increase in the number of search calls for CPM-Report leads to a significant improvement in both performance metrics, as the original agent (in contrast to the others) inherently tends to terminate too early, corrected by RAAC" — [S24], body, results discussion
- **C221** [quoted] Deep search agents both over-search and stop prematurely; the cause is a misaligned decision boundary from outcome-centric training — "This causes over-search (redundant searching despite sufficient knowledge) and under-search (premature termination yielding incorrect answers)." — [S26], abstract
- **C222** [quoted] Accuracy-centric RL rewards fix under-search by over-searching: over-search rate 0.196 to 0.263, average queries up over 60% — "the OSR increases (from 0.196 to 0.263), and the average search queries (ASQ) rise by over 60%" — [S27], body, analysis of RL rewards
- **C223** [quoted] DAS preference alignment gave highest EM in nearly all configurations and fewer search queries and less inference time vs RL baselines (no single headline % in prose) — "DAS achieves the highest accuracy, as measured by exact match (EM), in nearly all configurations. Furthermore, the method enhances operational efficiency by significantly reducing both inference time and the average number of search queries (ASQ)" — [S27], sec Main Results
- **C224** [quoted] Ablation: removing agent termination criteria gave the largest quality drop (HAA 82.09 to 73.67, coverage 4.31 to 4.02) and the agent stopped earlier (public tool calls 327 to 224) — "Removing agent termination yields the largest degradation: HAA falls from 82.09 to 73.67 and coverage from 4.31 to 4.02. This variant also stops earlier, with tool calls dropping from 327 to 224 (public) and from 90 to 64 (internal), indicating premature termination before sufficient evidence is gathered." — [S28], sec 5.4 Ablation (internal sales-enablement task)
- **C225** [quoted] Same ablation: removing the plan DAG raised time from 47 to 222 minutes and search calls 327 to 368 while lowering HAA 82.09 to 76.40 — "HAA drops from 82.09 to 76.40 and coverage falls from 4.31 to 4.10, while execution time increases from 47 to 222 minutes" — [S28], sec 5.4 Ablation
- **C226** [quoted] Five frontier agents across four environments (Sokoban, Search-R1, Warehouse, SWE-bench) are over-optimistic and keep spending on tasks unlikely to succeed — "frontier models are consistently over-optimistic, continue spending on tasks that are unlikely to succeed, instead of alerting the user early" — [S29], abstract
- **C227** [quoted] An early-stop policy keyed on "impossible" predictions saved 28-64% of tokens on failed trajectories for a 1.6-4.2 pp success-rate cost — "An early-stop policy keyed on impossible predictions saves between 28\% and 64\% of tokens on failed trajectories at a cost of only 1.6 to 4.2 percentage points in success rate." — [S30], sec 1 contributions
- **C228** [quoted] Task success correlates only weakly with budget-interval accuracy (r about 0.35) — "Task success correlates only weakly with interval hit rate ( r{\approx}0.35 )" — [S30], sec 1 contributions (math alttext)
- **C229** [quoted] Raising the tool-call budget alone does not keep improving web-search agents: they lack budget awareness and hit a ceiling — "simply increasing the tool-call budget fails to improve performance, as agents lack “budget awareness” and quickly hit a performance ceiling" — [S31], abstract
- **C230** [quoted] Gemini-2.5-Pro ReAct accuracy rose only 10.3 to 10.5 to 12.6% at budgets 10, 30, 100 tool calls while cost rose 5.2 to 9.9 cents — "ReAct 10 10.3 7.87 0.60 5.2 30 10.5 13.77 1.33 8.0 100 12.6 14.24 1.36 9.9 + Budget Tracker 10 12.8 8.48 1.09 6.8" — [S31], Table 2 (columns: budget, Acc %, #search, #browse, cost in cents)
- **C231** [quoted] A budget-tracker plug-in at budget 10 matched ReAct at budget 100 with 40.4% fewer searches, 19.9% fewer browses and 31.3% lower cost — "Budget Tracker achieves comparable accuracy with less budget (10 vs. 100), while using 40.4% fewer search calls, 19.9% fewer browse calls, and reducing overall cost by 31.3%." — [S31], sec on Table 2
- **C232** [quoted] A stop-after-five-tool-free-iterations rule improves ReAct but plateaus; budget tracking moves the cost-performance Pareto frontier — "this strategy improves ReAct but eventually hits a ceiling. Budget Tracker sustains gains beyond this plateau and advances the cost–performance Pareto frontier" — [S31], sequential scaling, Figure 5 text
- **C233** [quoted] Budget forcing (making the agent search longer) helps at first then degrades; GLM-4.5 BrowseComp 19% to 27% before degrading — "GLM-4.5 ( Zeng et al., 2025 ) improves from 19% to 27%, and Qwen3-0527 from 8% to 18% on the challenging BrowseComp benchmark ( Wei et al., 2025 ) . However, excessive budget forcing eventually degrades performance." — [S32], sec 1 Introduction
- **C234** [quoted] For GLM-4.5 on BrowseComp, +10 points (30 to 40%) costs ~500 extra tool calls by scaling search, ~100 by adding a verifier — "for GLM-4.5, raising accuracy from 30% to 40% requires roughly 500 additional tool calls. In contrast, adding a verifier achieves the same 10-point accuracy increase with only about 100 extra calls." — [S32], sec 1 Introduction, Figure 1
- **C235** [quoted] Moderate reranking gave larger gains than more search-time reasoning, matching accuracy at substantially lower cost (BrowseComp-Plus, effective-token-cost metric) — "moderate reranking often yields larger gains than increasing search-time reasoning, achieving comparable accuracy at substantially lower cost" — [S33], abstract
- **C236** [quoted] DeepRewind (commitment control) cut premature commitments 59.1% and raised insight recall 3.6 pp vs Open Deep Research — "DeepRewind improves insight recall by 3.6 percentage points and reduces premature commitments by 59.1% relative to Open Deep Research" — [S34], abstract
- **C237** [quoted] LangChain Open Deep Research bounds a run with three config caps, defaults: 5 concurrent research units (sub-agents), 6 supervisor iterations, 10 tool-call iterations per researcher step — "Maximum number of research units to run concurrently. This will allow the researcher to use multiple sub-agents to conduct research." — [S35], lines 64-112 (max_researcher_iterations default=6, max_react_tool_calls default=10), main branch fetched 2026-12-08
- **C239** [quoted] One developer reported o4-mini-deep-research in background mode ignoring max_tool_calls with 100+ searches; no official reply seen — "It seems to totally ignore what I set for max_tool_calls, often having 100+ “response.web_search_call.completed” in the stream output." — [S37], opening post (topic has one post, no replies)
- **C240** [quoted] The current OpenAI web-search guide exposes return_token_budget (default or unlimited) and warns unlimited raises latency and cost — "Use `unlimited` selectively because it can increase latency and cost." — [S38], served as "# Web search" guide, section "Run longer web research"
- **C241** [inference] Published evidence favours evidence-coverage or novelty stopping and budget awareness over raw budget: these cut calls/cost 14 calls to 31% with accuracy flat or up; but removing termination criteria made an agent stop too early, and some agents stop too early natively, so the gain depends on whether the host over- or under-searches — from [C211], [C216], [C219], [C220], [C222], [C224], [C231]
- **C242** [inference] Anthropic's "token usage explains 80% of variance" is cross-run correlation; controlled studies find extra budget alone saturates or degrades, so it does not show that a bigger budget causes better answers — from [C201], [C229], [C230], [C233]

### Q3 — what transfers to /research v7.3.0 and how to check it — answered with a gap

- **C301** [quoted] The gatherer's stopping ceiling is a fixed count of searches and page reads, set by judgement, not measurement — "Ceiling: four searches and three full page reads per sub-question. These numbers are a judgement, not a measurement" — [S39], § When to stop
- **C302** [quoted] The mechanical quote check never decides whether a report is saved — "Its result **never changes whether the report is saved**" — [S40], § Save
- **C303** [quoted] The mechanical quote check tests only that the quote is present on the cited page — "It fetches each cited page (GitHub through `gh`, a PDF through `pdftotext`, where installed) and looks for the quote of every `quoted` claim" — [S40], § Save
- **C304** [quoted] The auditor's SUPPORTED verdict requires both a verbatim quote and a claim that says no more than it — "the quote is in the source, word for word, and the claim says no more than the quote does" — [S41], § Verdicts
- **C305** [quoted] The auditor is told to prefer the stricter verdict, citing a 3%-to-18% spread from checker strictness — "how strict the checker is moves the measured error rate of the same report from about 3% to about 18%" — [S41], § Verdicts
- **C306** [quoted] One n=1 comparison put the bundled deep-research workflow at ~7.09M tokens vs ~119k for this skill, 96.4% vs 93.4% supported claims — "measured once (2026-09-30, n=1) at ~7.09 M tokens against ~119 k for this skill, for 96.4% against 93.4% supported claims" — [S42], § Answer-returning research tools
- **C307** [measured] Across 16 audited reports in jarvis docs/research, 2748 claims: 2275 SUPPORTED, 443 PARTIAL, 16 UNSUPPORTED, 14 UNCHECKABLE (17.2% not SUPPORTED) — Own measurements, M1
- **C308** [quoted] A gatherer already stops a sub-question on low novelty (two empty searches in a row), at the fixed ceiling, or at the ledger cap — "after two searches in a row with nothing new, at the" — [S40], § Gathering: the claim ledger
- **C309** [quoted] The skill composes the report only from the claim ledger written while reading — "The report is composed from the ledger and from nothing else." — [S40], § Gathering: the claim ledger
- **C310** [inference] `/research` already applies claim-level, source-linked composition, the writer-side method with a measured hallucination reduction — from [C121], [C309]
- **C311** [inference] The skill's `--quotes` check tests presence, the layer that is high (links >94% valid) and decoupled from support (39–77% factual accuracy), so the support judgement rests on the auditor alone — from [C303], [C304], [C114], [C108]
- **C312** [inference] The auditor's strictness is set by instruction, not validated against human labels; the published fix is gold validation, and human gold is itself noisy — from [C117], [C118], [C119], [C305], [C134]
- **C313** [inference] In this repo's audits overstatement (PARTIAL 443 of 2748, 16.1%) outnumbers unsupported claims (16 of 2748, 0.6%) about 28 to 1 — from [C307], [C304]
- **C314** [inference] Neither the quote check nor the auditor tests whether a faithfully cited source is true; that failure is outside grounding verification — from [C303], [C304], [C124], [C126]
- **C315** [inference] The skill has a novelty stop and a judgement-set count ceiling; the measured gains came from per-claim sufficiency stopping and budget awareness, while removing sufficiency criteria caused premature stopping — so a sufficiency test could sit next to the novelty rule, not in place of the ceiling; HALT's savings depend on how much the host over-searches, and whether the skill's gatherers over-search is not measured — from [C301], [C308], [C214], [C216], [C219], [C231], [C224]
- **C316** [inference] The skill runs at roughly 1/60 of the bundled workflow's tokens for a 3-point lower supported rate (93.4% vs 96.4%, n=1), and the published evidence read does not show that more budget by itself causes better answers, so the sources read give no measured case that more subagents or budget would pay for their tokens — from [C306], [C203], [C202], [C242]
- **C317** [inference] The audit tables already give a per-report yardstick (share not SUPPORTED) that a read-only script computes, usable as the before/after measure for skill changes — from [C307]

## Disconfirming evidence

- [C111], [C128], [C117] — query: `LLM citation verifiers unreliable NLI attribution evaluator fails human agreement low citation faithfulness` — counter-evidence found: verifier verdicts depend on the instrument ([C117], [C118]) and factual-support judges are statistically indistinguishable ([C128]). A search summary also mentioned medical NLI models correlating poorly with doctors (arXiv 2506.06605); it was not read and is not a claim.
- [C101], [C121] — query: `post-hoc citation does not improve faithfulness post-hoc attribution worse than generation-time citation LLM` — no paper shows post-hoc citation failing outright. The trade-off is mixed: post-hoc citation covers more, generation-time citation is more precise ([C137], [C138]). Nothing contradicts CLAIMWRITER's gain.
- [C105] — query: same as the first, plus the paper's own weak-model result — the gain depends on the model: gpt-5-nano ignored the liveness tool ([C107]), and liveness does not test support ([C108], [C114]).
- [C209], [C241] — query: `deep research agent test-time scaling more search calls budget improves accuracy BrowseComp 2026` — partial counter-evidence. Budget forcing raises accuracy at first ([C233]). DeepDive (arXiv 2509.10446, snippet only, not read) reports performance rising with tool-call budget. The same papers also report degradation or a costly ceiling ([C233], [C234], [C229]).
- [C227], [C241], [C315] — query: `early stopping hurts deep research agents premature termination under-search accuracy loss` — confirmed counter-evidence: removing termination criteria caused early stopping and lower quality ([C224]); under-search is a named failure ([C221]); RAAC had to extend an agent that stopped early ([C220]); early stopping cost 1.6–4.2 pp ([C227]). R3 is therefore framed as an addition with a trial, not a replacement.
- [C307], [C313] — no search; a self-check of the tally instead. The tally counts only rows of a `## Audit` table whose first cell is a claim ID and whose second cell is a verdict. Reports without such a table are skipped, so the 16 reports are the audited v7 reports, not every report in `docs/research/`.

## Coverage

| Channel | Read | Gap |
|---|---|---|
| Users | [S37] | One forum report only. Hacker News was not searched: the question asked for published methods and measurements. |
| Specialists | [S1], [S17], [S35], [S38] | Perplexity and Google Gemini deep-research docs were not found by the one combined vendor search. The LangChain ODR blog was not read. |
| Data | [S2]–[S16], [S18]–[S34] | Some figures are cited second-hand (SemanticCite, CiteGuard, Yuan et al. 2026). No judge–human agreement number is given for 2605.06635. |
| Adversarial | [S11], [S29], [S30], [S32] | Failure modes come from papers, not post-mortems; no "why we moved off" write-up on deep-research verification was found. |

Declared overruns:
- Q1: eight targeted page reads against a ceiling of three.
- Q2: five searches against four, and nine page reads against three.

Both overruns come from the dispatch, which asked for the bodies of all six earlier leads. In Q2 the extra searches kept finding new quantitative results.

Tools: built-in WebSearch and WebFetch, `curl` + grep on arXiv HTML, and `pdftotext` for the OpenAI system card. No connector was used.

Some Q2 numbers come from arXiv MathML alt-text, so the rendered page may differ in typography, for example the dash in "57.9–74.0%".

## Own measurements

### M1 — audit verdicts across this repo's audited reports

Command: `python -X utf8 tally.py C:/Users/petrk/GitHub/jarvis/docs/research` (read-only; for every `docs/research/*.md` with a `## Audit` section, counts table rows whose first cell is a claim ID and whose second cell is SUPPORTED, PARTIAL, UNSUPPORTED, CONTRADICTED or UNCHECKABLE)
Output (trimmed to the totals):
```
reports: 16 claims: 2748 {'SUPPORTED': 2275, 'PARTIAL': 443, 'UNSUPPORTED': 16, 'CONTRADICTED': 0, 'UNCHECKABLE': 14}
share not SUPPORTED: 17.2%
```
Per-report rows, abbreviated: afk-orchestration-external-2026-10-06 313/62/2/0; memory-sync-backend-2026-10-17 192/21/0/0; experiment-data-capture-2026-12-06 147/20/0/0; reliability-autonomous-merge-stack-roadmap-2026-11-18 136/39/4/0. Each row gives SUPPORTED/PARTIAL/UNSUPPORTED/UNCHECKABLE as of the first run. That first run did not include UNCHECKABLE, which added 14 to the total.

## Open questions

- Auditor–human agreement run (bears on R1, R5; prescribed by R2) — needs-experiment — the auditor's agreement with human labels is unknown, so neither the stricter-verdict rule (R1) nor share-not-SUPPORTED as a yardstick (R5) is validated. It is settled by a labelled sample of already-audited claims (e.g. 50, stratified by verdict), labelled by the user blind to the auditor's verdict, with agreement reported per verdict.
- R3 trial (prescribed by R3, does not block it) — a per-part sufficiency stop has not been tried in this skill, and whether its gatherers over-search (the condition HALT's savings depend on) is unmeasured. It is settled by an A/B over the next few runs on share-not-SUPPORTED (M1) and tokens per run, with premature stops counted as `answered with a gap` statuses.
- Q1 gap — no vendor reports a before/after effect of its citation pass. It is settled only by a vendor publication. Perplexity and Gemini docs were not read; a next run could read them.
- Q2 gap — no measured study of fixed effort-scaling rules (Anthropic's, LangChain ODR caps) exists among the sources read. DeepDive (2509.10446) was not read.
- R4 — open — DeepDive (arXiv 2509.10446) reportedly shows performance rising with tool-call budget and was not read; reading it settles whether "more budget does not by itself buy accuracy" holds for agents trained for long-horizon search. Separately, the in-house comparison behind R4 is n=1 and shows the larger workflow 3 points ahead; repeating it on a few more questions settles whether ~60× tokens reliably buys only a few points.
- Two claims were removed in audit, leaving unanswered whether 2605.06635 publishes any judge–human agreement figure, and what OpenAI's current deep-research docs say about max_tool_calls (the cited guide URL now serves the Web search guide).
- Source credibility ([C314]) — out of grounding's reach. Whether the skill should flag single-source load-bearing claims is a next-run question: how do deep-research systems weight or cross-check source credibility, and with what measured effect?

## Sources

- [S1] https://www.anthropic.com/engineering/multi-agent-research-system — passage (fetched text, grep)
- [S2] https://arxiv.org/abs/2604.03173v1 — abstract page
- [S3] https://arxiv.org/html/2604.03173v1 — passage (fetched text, grep)
- [S4] https://arxiv.org/abs/2509.04499v1 — abstract page
- [S5] https://arxiv.org/html/2509.04499v1 — passage (fetched text, grep)
- [S6] https://arxiv.org/abs/2605.06635v1 — abstract page
- [S7] https://arxiv.org/abs/2607.20527v1 — abstract page
- [S8] https://arxiv.org/html/2607.20527v1 — passage (fetched text, grep)
- [S9] https://arxiv.org/abs/2608.28643v1 — abstract page
- [S10] https://arxiv.org/html/2608.28643v1 — passage (fetched text, grep)
- [S11] https://arxiv.org/abs/2607.20891v2 — abstract page
- [S12] https://arxiv.org/html/2605.06635v1 — passage (fetched text, grep)
- [S13] https://arxiv.org/abs/2607.08700v1 — abstract page
- [S14] https://arxiv.org/abs/2603.05912v2 — abstract page
- [S15] https://arxiv.org/abs/2512.17776v5 — abstract page
- [S16] https://arxiv.org/abs/2608.05179v1 — abstract page
- [S17] https://cdn.openai.com/deep-research-system-card.pdf — passage (fetched text, grep)
- [S18] https://arxiv.org/abs/2509.21557v2 — abstract page
- [S19] https://arxiv.org/html/2410.11217v1 — passage (fetched text, grep)
- [S20] https://arxiv.org/abs/2608.01913v1 — abstract page
- [S21] https://arxiv.org/html/2608.01913v1 — passage (fetched text, grep)
- [S22] https://arxiv.org/abs/2608.02009v3 — abstract page
- [S23] https://arxiv.org/html/2608.02009v3 — passage (fetched text, grep)
- [S24] https://arxiv.org/html/2608.15191v1 — passage (fetched text, grep)
- [S25] https://arxiv.org/abs/2608.15191v1 — abstract page
- [S26] https://arxiv.org/abs/2602.03304v1 — abstract page
- [S27] https://arxiv.org/html/2602.03304v1 — passage (fetched text, grep)
- [S28] https://arxiv.org/html/2604.24978v1 — passage (fetched text, grep)
- [S29] https://arxiv.org/abs/2606.00198v1 — abstract page
- [S30] https://arxiv.org/html/2606.00198v1 — passage (fetched text, grep)
- [S31] https://arxiv.org/html/2511.17006v2 — passage (fetched text, grep)
- [S32] https://arxiv.org/html/2510.06135v1 — passage (fetched text, grep)
- [S33] https://arxiv.org/abs/2601.14224v2 — abstract page
- [S34] https://arxiv.org/abs/2609.36344v1 — abstract page
- [S35] https://raw.githubusercontent.com/langchain-ai/open_deep_research/main/src/open_deep_research/configuration.py — passage (fetched text, grep)
- [S36] https://developers.openai.com/api/docs/guides/deep-research — snippet only
- [S37] https://community.openai.com/t/max-tool-calls-being-ignored/1367417 — snippet only
- [S38] https://developers.openai.com/api/docs/guides/deep-research.md — passage (fetched text, grep)
- [S39] https://github.com/Osasuwu/jarvis-private/blob/2a97deaa994a83781e246ceaebc78e615798ddc5/skills/research/LEDGER.md — read in full (skill v7.3.0)
- [S40] https://github.com/Osasuwu/jarvis-private/blob/2a97deaa994a83781e246ceaebc78e615798ddc5/skills/research/SKILL.md — read in full (skill v7.3.0)
- [S41] https://github.com/Osasuwu/jarvis-private/blob/2a97deaa994a83781e246ceaebc78e615798ddc5/skills/research/AUDITOR.md — read in full (skill v7.3.0)
- [S42] https://github.com/Osasuwu/jarvis-private/blob/2a97deaa994a83781e246ceaebc78e615798ddc5/skills/research/TOOLING.md — read in full (skill v7.3.0)

## Audit

| Claim | Verdict | Note |
|---|---|---|
| C101 | SUPPORTED |  |
| C102 | SUPPORTED |  |
| C103 | SUPPORTED | absence checked against S1 page text: no citation-accuracy or before/after number |
| C104 | SUPPORTED |  |
| C105 | SUPPORTED |  |
| C106 | SUPPORTED |  |
| C107 | SUPPORTED |  |
| C108 | SUPPORTED |  |
| C109 | SUPPORTED |  |
| C110 | SUPPORTED |  |
| C111 | SUPPORTED |  |
| C112 | SUPPORTED |  |
| C113 | SUPPORTED |  |
| C114 | SUPPORTED |  |
| C115 | SUPPORTED |  |
| C116 | UNSUPPORTED | inference does not follow from C113/C114 (neither mentions human calibration or its absence); removed |
| C117 | SUPPORTED |  |
| C118 | SUPPORTED |  |
| C119 | SUPPORTED |  |
| C120 | SUPPORTED |  |
| C121 | SUPPORTED |  |
| C122 | SUPPORTED |  |
| C123 | PARTIAL | Table 4 judge is GPT-5.4-mini, while the CLAIMPROBE judge for main results is GPT-5.5; claim narrowed |
| C124 | SUPPORTED |  |
| C125 | SUPPORTED |  |
| C126 | SUPPORTED |  |
| C127 | SUPPORTED |  |
| C128 | SUPPORTED |  |
| C129 | SUPPORTED |  |
| C130 | SUPPORTED |  |
| C131 | SUPPORTED |  |
| C132 | SUPPORTED |  |
| C133 | SUPPORTED |  |
| C134 | SUPPORTED |  |
| C135 | SUPPORTED | read via pdftotext; column order GPT-4o, o1, o3-mini, deep research confirmed |
| C136 | SUPPORTED |  |
| C137 | SUPPORTED |  |
| C138 | SUPPORTED |  |
| C139 | PARTIAL | 'no source read' / 'only' overreached (S7, S11 report other post-hoc checks); narrowed to the two vendors read |
| C201 | SUPPORTED |  |
| C202 | SUPPORTED |  |
| C203 | SUPPORTED |  |
| C204 | SUPPORTED |  |
| C205 | SUPPORTED |  |
| C206 | SUPPORTED |  |
| C207 | SUPPORTED |  |
| C208 | SUPPORTED | absence checked against S1 page text |
| C209 | SUPPORTED |  |
| C210 | SUPPORTED |  |
| C211 | SUPPORTED | quote is in MathML alttext of S21; script NOT FOUND is a rendering artefact |
| C212 | SUPPORTED | quote is in MathML alttext of S21; script NOT FOUND is a rendering artefact |
| C213 | SUPPORTED |  |
| C214 | SUPPORTED |  |
| C215 | SUPPORTED |  |
| C216 | SUPPORTED |  |
| C217 | SUPPORTED | quote is in MathML alttext of S23; script NOT FOUND is a rendering artefact |
| C218 | SUPPORTED |  |
| C219 | SUPPORTED |  |
| C220 | SUPPORTED |  |
| C221 | SUPPORTED |  |
| C222 | SUPPORTED |  |
| C223 | SUPPORTED |  |
| C224 | SUPPORTED |  |
| C225 | SUPPORTED |  |
| C226 | SUPPORTED |  |
| C227 | SUPPORTED |  |
| C228 | SUPPORTED | quote is in MathML alttext of S30; script NOT FOUND is a rendering artefact |
| C229 | SUPPORTED |  |
| C230 | SUPPORTED |  |
| C231 | SUPPORTED |  |
| C232 | SUPPORTED |  |
| C233 | SUPPORTED |  |
| C234 | SUPPORTED |  |
| C235 | SUPPORTED |  |
| C236 | SUPPORTED |  |
| C237 | SUPPORTED |  |
| C238 | UNSUPPORTED | S36 read: it now serves the Web search guide and contains no max_tool_calls passage; removed |
| C239 | SUPPORTED | S37 read via Discourse JSON; relabelled quoted with the post's text; topic has one post, no replies |
| C240 | SUPPORTED |  |
| C241 | PARTIAL | 'stopping on low novelty can stop too early' rests on no claim; rewritten to C224/C220 |
| C242 | SUPPORTED |  |
| C301 | SUPPORTED |  |
| C302 | SUPPORTED |  |
| C303 | SUPPORTED |  |
| C304 | SUPPORTED |  |
| C305 | SUPPORTED |  |
| C306 | SUPPORTED |  |
| C307 | SUPPORTED | totals and percentages match recorded output |
| C308 | SUPPORTED | quote is truncated at a line break; full sentence in S40 lists novelty, ceiling, ledger cap |
| C309 | SUPPORTED |  |
| C310 | SUPPORTED |  |
| C311 | SUPPORTED |  |
| C312 | PARTIAL | 'one labeller's agreement is an upper bound' does not follow from the named claims; dropped |
| C313 | SUPPORTED |  |
| C314 | SUPPORTED |  |
| C315 | PARTIAL | transfer assumed gatherers over-search, which C216 makes a condition of HALT's gains; condition added |
| C316 | PARTIAL | 'near-equal supported rate' rounds in the favourable direction (3 points, larger workflow ahead) and 'no case' overreached; narrowed |
| C317 | SUPPORTED |  |

Label verdict: open — R4 rests on an unread source (DeepDive, reported to show accuracy rising with tool-call budget) and on an n=1 comparison; R1 and R5 wait on the auditor–human agreement run.
Quote check: 80 quoted claim(s): 76 found, 0 changed, 4 NOT FOUND, 0 unfetchable, 0 no source — the 4 NOT FOUND (C211, C212, C217, C228) are in the pages' MathML alttext, read with curl; kept.

## Disposition

| Recommendation | State | Where |
|---|---|---|
| Keep the ledger-first composition, the fresh-context auditor and the stricter-verdict rule unchanged; the published evidence supports them | deferred | unfiled: unattended run with no issues allowed; waits on the R2 experiment, proposed as an issue in the run's final message |
| Validate the auditor against human labels: have the user label a sample of already-audited claims, measure agreement per verdict, and only then tune strictness | deferred | unfiled: unattended run with no issues allowed; proposed in the final message as an `experiment` issue in Osasuwu/jarvis-private (the skill's home) |
| Add a per-part sufficiency stop for gatherers: a sub-question stops when every part it names has a quoted claim and a disconfirming search, next to the existing novelty rule and ceiling; trial it against the current rule on share-not-SUPPORTED and tokens per run | deferred | unfiled: unattended run with no issues allowed; proposed in the final message as an `experiment` issue in Osasuwu/jarvis-private; carrier if it lands: skills/research LEDGER.md § When to stop, since the gatherer reads that file and a skill text is the cheapest carrier that reaches it |
| Do not add subagents or raise budgets | deferred | unfiled: unattended run; next /research run reading DeepDive (arXiv 2509.10446), proposed in the final message |
| Use the share of claims not SUPPORTED per audited report (M1 script), plus tokens per run, as the before/after measure for R2 and R3 | deferred | unfiled: unattended run with no issues allowed; waits on the R2 experiment |
