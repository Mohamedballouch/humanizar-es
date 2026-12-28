# Evidence

Every measurement of the recipe (`rewrite.py` → hand fixes → `join.py`), taken by hand in
[Grammarly's AI detector](https://www.grammarly.com/ai-detector) in October 2026, one scan
per version, with the box cleared before pasting. The Spanish test essays belong to a user
and are not published; their numbers are. The English examples are in `examples/en/`.

## 1. The full recipe

| Essay | Original rewritten by `rewrite.py` | `rewrite.py` + fixes + **`join.py`** |
|---|---|---|
| 🇪🇸 Aristotle: act and potency, 1,990 words, 11 paragraphs | 45% (the original, first half) | **0% and 0%** (two halves, `--pauses 2`) |
| 🇪🇸 Tourism and AI in Chiapas, 1,150 words, 9 paragraphs | 77% | **0%** |
| 🇪🇸 Dragon Ball and its generation, 910 words, 7 paragraphs | 84% | **10%** |
| 🇪🇸 An AI classification model, 690 words, 5 paragraphs | not measured | **0%** |

Hand fixes: 21 in Chiapas and 16 in Dragon Ball. Concepts kept: 37 of 38 in Chiapas
("itinerarios" became "rutas") and 24 of 24 in Dragon Ball.

The third Spanish essay was the first run of the published skill (v2.0.0), done by an
agent following `SKILL.md` step by step: 9 hand fixes (one restored a negation the model
had inverted), 18 of 18 concepts, about 4 minutes on CPU.

The fourth essay (October 7) ran the 3.0.0 pipeline: copy guard, `--only` regeneration
of five paragraphs, 7 + 3 hand fixes of one to three words, `--pauses 2` and 12 logical
connectors; 24 of 24 concepts. Grammarly reads about 1,400 words, so it was measured in
halves (1,081 and 937 words, with headings).

## 2. What Grammarly punishes: one change at a time

Base: the `rewrite.py` output of the Dragon Ball essay, **without fixes**. Each version
applies a single change.

| Version (same base) | Grammarly |
|---|---|
| Base, unchanged | 84% |
| Random double spaces | 84% |
| Remove ~35% of commas | 60% |
| Splice ~50% of sentences with commas | 54% |
| Join ~60% of sentences with "y" | 40% |
| **Join every sentence of each paragraph with "y"** | **8%** |
| Same, in 4 paragraphs instead of 7 | 8% |
| The original **without** `rewrite.py`, join ~60% | 66% |
| The original **without** `rewrite.py`, join all | 57% |

What it shows:

1. **Grammarly looks at sentence rhythm**, not typography: double spaces moved nothing,
   and the more sentences are joined, the lower the score.
2. **Joining sentences beats any punctuation error**, and adds none.
3. **Both steps are needed.** Joining without rewriting first stopped at 57%; rewriting
   without joining, at 84%.
4. **The number of paragraphs doesn't matter** (8% with 7 and with 4).

## 2b. Hand fixes and pauses: one change at a time (fourth essay)

Same essay, same base-model rewrite; second half unless noted.

| Version | First half | Second half |
|---|---|---|
| All joined; 23 hand fixes, three of them sentence-sized (one pasted back from the original) | 0% | 3% |
| The sentence-sized fixes regenerated with `--only`; bibliography removed | not measured | 3% |
| The two paragraphs still carrying 4–5-word fixes regenerated too | not measured | **0%** |
| `--pauses 2` + 12 connectors, a block could be a single sentence | 6% | **0%** |
| `--pauses 2` + 12 connectors, every block two or more sentences | **0%** | **0%** (same text) |

What it shows:

1. **Hand fixes of four or more words are measurable.** The 3% survived removing the
   bibliography and went away only when the paragraphs with bigger fixes were regenerated.
2. **Pauses are compatible with the rhythm step**, as long as no sentence is left alone.
   The 6% came from near-copies of the original standing between two periods; the same
   sentences inside longer blocks scored 0%.
3. **Logical connectors** («sin embargo», «por eso», «es decir»…), one or two words per
   swap, did not raise the score.

## 2c. ZeroGPT: what it measures, and how selection got it to 0% (fourth essay)

ZeroGPT was measured through the same service its web page uses, which returns the score
and the list of flagged sentences. **It is deterministic**: the same text gave the same
score every time (100% and 100%, 52.4% and 52.4%). Controls in every session: Unamuno's
prologue (1,685 words) and the author's chat messages, both 0%.

**One change at a time, same essay:**

| Version | ZeroGPT |
|---|---|
| The AI original (whole) | 34.3% |
| Rewritten by the base model, sentences unjoined | 33.9% |
| … every sentence of each paragraph joined | 44.0% |
| … `--pauses 2` (the version at 0% in Grammarly) | 52.4% |
| … the same, with headings, as handed in | 45.3% |
| Unamuno, joined with `join.py` (full and with pauses) | 0% and 0% |

What it shows:

1. **ZeroGPT scores sentence by sentence and weighs by words** (`aiWords / textWords`).
   Joining does not make human text look like AI, but a long sentence that contains one
   textbook clause is flagged whole, so joining amplifies what is left of the original.
2. **The base-model rewrite alone does not move ZeroGPT** (34.3% → 33.9%). It flags
   fluent, definitional sentences («La potencia activa es la facultad de…»).
3. **The same paragraph sampled several times gives very different scores.** Paragraph
   «potencia activa y pasiva», 8 samples, unjoined: 29% to 96%; joined: 100% in all.
   «Conclusión», 8 samples, joined: 0% in three, 58–100% in the rest.
4. **The stock opening comes from our own prompt.** `rewrite.py` starts each paragraph with
   the original's first two words. With «Aristóteles distingue…», 22 candidates of that
   paragraph scored 100% joined; starting with «La potencia» instead, the chosen candidate
   scored 0% with three different pause layouts. The introduction, starting with «Uno de»,
   was flagged in context with every candidate; with «Desde la», 0%.
5. **Context changes the score.** A paragraph at 0% alone was flagged inside the document,
   and the other way round; adding the bibliography moved one version from 0% to 10.2%. So
   candidates were measured inside the whole document, with and without bibliography.
6. **It is brittle.** Replacing «actus» with «acto» four times took a paragraph from 0% to
   43%; a three-word grammar fix, from 0% to 62%. Every fix was measured again; when one
   broke a paragraph, another candidate or a smaller fix was used.
7. **Selection needs a person.** One candidate passed but dropped a whole sentence about
   the contradiction between Parmenides and Heraclitus; another changed the quotation of
   Aristotle and added «(De Anima, libro i, cap. vi)», a reference that does not exist.
   Both were discarded; `rewrite.py` now rejects changed quotes and invented references.

**Result:** 7 of 11 paragraphs replaced by selected candidates (two with another opening),
24 of 24 concepts, both quotations of Aristotle verbatim. Measured by the author on the
public sites: **ZeroGPT 0%** (whole text), **Grammarly 0% and 0%** (halves), **GPTZero 0% AI ·
2% mixed · 98% human** (whole text, and the second half alone). 92 candidates were
generated and more than 200 versions scored to get there.

## 2d. English (October 7): ZeroGPT at 0%, and what GPTZero's English model sees

Two AI-generated English essays: the repo's example on remote work (601 words) and one on
electric vehicles (673 words). Same pipeline: base-model rewrite, ≤3-word fixes,
`--pauses 2`, and for the second essay, selection of candidates for three paragraphs.

**Controls.** Hacker News comments from March 2016 (human, pre-LLM, 363–766 words): ZeroGPT
1.5%, GPTZero 100% human. **Emerson's *Self-Reliance* (1841) scored 64.5% AI in ZeroGPT**:
famous classic texts are false positives, so they make bad controls. The two AI originals:
100% in ZeroGPT, 100% AI in GPTZero.

| | ZeroGPT | GPTZero (model 4.1o) |
|---|---|---|
| Remote work · original | 100% | 100% AI |
| Remote work · rewritten, `--pauses 2` | **0%** | 100% AI |
| Electric vehicles · original | 100% | — |
| Electric vehicles · after selection (3 paragraphs) | **0%** | — |

**GPTZero's newer English model reads base-model paraphrases: the next milestone.** Spanish is scored by GPTZero's
model 4.1m, which reads our output as human; English is scored by model 4.1o, which does
not. Every variant below scored 100% AI on the whole remote-work essay, with a valid
control in the same session:

| Variant (whole document) | GPTZero 4.1o |
|---|---|
| Qwen3-4B + HIP, one pass, unjoined and joined | 100% AI |
| … two passes (faithful: 13/13 concepts, 0–32% copied) | 100% AI |
| … temperature 1.3 | 100% AI |
| … paragraphs mixed from the three versions above | 100% AI |
| Llama 3.1 8B **base**, few-shot paraphrase | 100% AI |
| Mistral 7B **base**, two temperatures | 100% AI |
| Three middle paragraphs only (285 words) | 100% AI |
| **One paragraph alone (~100 words)** | 76–99% human |

A single paragraph passes only because it is short: from ~250 words on, GPTZero's English
model recognizes text written by a language model, base or chat, from three model families.
A different method is needed for it (for example, a base model fine-tuned on human English
prose). Contributions welcome. Note: GPTZero's percentages are the model's confidence in its
classification of the whole text, not a share of the words.

## 2e. A journal abstract with the real model (October 26): fidelity, not detectors

One English abstract, 294 words in one paragraph, 41 concepts, 19 figures (a «−0.7», en-dash
ranges, British spelling). Qwen3-4B-Base Q8_0 + HIP on 4 CPU cores. **No detector was run:
these rows are about what the pipeline keeps and loses.**

| Run | Whole tries passed | Parts | Time | After the guards |
|---|---|---|---|---|
| 1 (5.4.1) | 0 of 6 | 4, 1 kept as the original | 15 min | Every check passed; reading found «supervised» for «controlled», «generated without having seen» for «made after» (an inversion), a garbled sentence, and «6.7%\%» |
| 2 (5.5.0) | 0 of 6 | 4, all rewritten | 13 min | Every check passed; reading found «teams of three agents» (six), «as measured by throughput» (a mechanism made a measurement), a garbled sentence. Parts 2 and 3 redone with `--part`: 6 tries kept the original, 15 tries passed, one with stray `$` |
| 3, `--protect-terms` | 0 of 6 | 4, 1 kept as the original | 18 min | Every check passed; the model put a locked term in the wrong place («the optimiser's curse directives») and lost the parentheses of a list |
| 4, LaTeX (5.7.0) | 0 of 2, then split | 4, 1 kept as the original, 1 copied 59% | 16 min | The abstract with 5 `\cite` and 6 inline formulas: every citation and formula kept in place, the rest of the file identical, the PDF compiled. Reading found «no significant difference in superiority or equivalence» for «neither superiority nor equivalence is established» (the added-negation report named it), «starts» lost, the off-window sentence garbled again, «at» lost |
| 5 (5.8.0, llama-server) | 0 of 2, then split | 4: part 2 kept as the original, part 3 lost «B = 3»; then candidates for parts 2, 4 and 1 | 8 min + 14 min of candidates | Reading found «the optimistic predictions … were confirmed by the optimiser's curse» (the CLAIM flag named it), «supervised by a simulator» for «through», «maximum estimate» for «point estimate». Candidates: part 2 gave 1 of 18 tries, then 3 of 8 («teams … trained to work on … four test days», «without changing the energy cost»), part 4 one inversion («expected gains … lower than the realised gains») and «validated by the optimiser's curse», part 1 a supervisor that «starts or ends an event». Final: one candidate per part, 9 fixes of 1–3 words (15 words), every check passed, 4 sentences of 51–96 words |

Run 5 also found three faults in the workflow, fixed in 5.8.0: a part candidate is saved as
the whole paragraph, so adopting part 4's after part 2's put the old part 2 back; a candidates
run wrote back the parts record it had read at its start; and candidates were ranked by tells
alone, so the one that wrote «without changing the energy cost» looked as good as the rest.
Candidates now carry the review sheet's flags and are ranked by them.

What it changed: concepts now match across hyphens, apostrophes and spelling; `\%` and `$…$`
are repaired; added counts in words («three») are added figures; added negations are
reported; a long paragraph is split after 2 whole tries; parts can be redone and get
candidates one by one; `--words-per-period` keeps a long paragraph's sentences readable.
`--protect-terms` did not help on this abstract and stays off. The LaTeX placeholders for
`\cite` and math, which sit after a word or in brackets, held in every try; the ones for
terms inside a noun phrase did not. Reading every paragraph
against the original (step 6) caught what no check did, in all three runs.

## 2f. Citations in a manuscript paragraph, and a Word file, with the real model (October 29)

Same model and machine as 2e. **No detector was run.** A 74-word Markdown paragraph with every
kind of citation a manuscript carries: «(Smith et al., 2020; Lee & Park, 2019)», «[12],
[14]–[16]», «Wang (2021) reports», «Kim (2020, p. 4)», and two inline formulas.

| Code | Usable tries | What the usable ones did |
|---|---|---|
| 5.7.0, citations as plain words | 1 of 24 | «[12], [14]–[16]» became «(12), (14) - (16)», and every check passed |
| first placeholders: the year of a narrative citation locked | 2 of 24 | one dropped the authors («… are noisy (2021)», «the formulation of (2020, p. 4)»), one wrote «[14]--[16]» |
| narrative citations as words, a numbered cluster as one piece (12 tries, logged) | 2 of 12 | faithful |
| the same 12 outputs through 5.8.0's checks (replayed) | 6 of 12 | one inverted the finding («controllers are out-performed by rule based scheduling»: the new COMPARISON flag names it), one overstated it («gains shrink» -> «advantages disappear»), two faithful |

Why the 12 logged tries were refused: a concept 5 times (three times «on-site microgrid»:
twice «microgrids on-site», once «on-site» really dropped; «the cost of outages»; «price
predictions»), a placeholder 4 times (repeated at a sentence end twice, all four written as
«(1)»… «(4)» once, renumbered once), copied once. Two tries wrote «Wang [2021]» and «Kim
[2020, p.4]», which would have passed every check. 5.8.0 repairs both bracket habits and
matches a two-word term in the orders English moves it into; a dropped «on-site» and «price
predictions» are still refused.

A thesis-like Word file (four prose paragraphs; a Zotero citation field, a superscript
citation, a hyperlink, an italic species name, a tracked change and a citation manager's
bibliography field): three paragraphs rewritten in 47 seconds, the fourth kept as a title,
the tracked-change paragraph and the bibliography untouched. Every piece came back in place,
all 22 figures and 5 concepts held, and the review sheet flagged nothing. Reading found
«minimize» for «reduce» and «as shown in public dataset» (its article lost): two one-word
fixes, now made with `fix.py`. It also found «simulation ¹», a space before the superscript
citation; a piece written against the word before it now stays against it.

## 2g. Loading the model once (October 29)

The cost of a try that writes one token, on 4 CPU cores, the same 74-word paragraph:
`llama-completion` 12.9 s cold, then 6.3 and 6.8 s (a new process loads the model every time);
llama-server 4.1 s to load once, then 3.3 s for a new prompt and 0.1 s for the same prompt
again. Six whole tries took 28.2 s each with `llama-completion` and 25.4 s through the server
(22.0 s without one try slowed by other work on the machine). Not measured on a GPU.

The Word file of 2f through the whole pipeline in this mode: the model loaded once (12 s), the
three paragraphs were rewritten in 35 s in all, and the server was gone at the end; join,
check (22 of 22 figures) and the PDF followed. The review sheet flagged one pair, a negation
added: «noisy price forecasts shrink their gains» had become «they perform no better than the
rule-based controller when price forecasts are noisy», a claim the paper never made, so that
paragraph is one to regenerate. Reading found two more: «in manufacturing other lines»
(the bold «manufacturing» is a placeholder; `fix.py … "in [2] other lines" "in other [2]
lines"` put it back, its bold kept) and «as the reward» dropped after the formula, which no
check sees.

## 2h. A second journal abstract with the real model (December 24): concepts, refused tries, joins

One English abstract, 169 words in one paragraph, no figures, 31 concepts at first.
Qwen3-4B-Base Q8_0 + HIP through llama-server, on llama.cpp built from source with
`install_model.py --build-llama`, 4 CPU cores. **No detector was run: these rows are about
what the pipeline keeps, loses and reads like.**

| Run | What happened |
|---|---|
| 1 (5.9.0, 31 concepts) | 0 of 2 whole tries, then 2 parts: part 1 kept as the original (every try lost «framework» or «improv*»), part 2 rewritten. 196 s, after 111 s of loading the model cold |
| 2, part 1 again without «framework», «improv*» and «maintain*» (28 concepts) | passed at try 6: «framework» came back as «approach», «improving resilience» as «enhancing resilience» |
| 3 (5.10.0, the 31 concepts, `--max-words 100`) | part 2 kept as the original, and the new `.refused.md` showed why: «is expected to reduce» -> «which will reduce» (a hedge lost), «if not improving» dropped, «effectiveness» -> «operational efficiency», «decision-making model» -> «decision model». 2 min 9 s |

After run 2 every check passed. Reading found «popular» -> «importance», «still unexplored»
-> «unexplored» and two dropped articles: four fixes of one word with `fix.py`. The review
flagged one pair, wrongly: «maintaining, if not improving,» -> «maintain or improve» as a
lost «not improving». `join.py --pauses 2` wrote «… of the power grid and while its
application …» and «… is still unexplored and in this paper, a … approach is proposed», and
«… formulated as a Markov Decision Process (MDP) model and a case study … is conducted»,
which reads as if the case study were part of the model (one swap to «;»). Final, with
5.10.0's joins: 3 sentences of 84, 60 and 44 words, 169 -> 187 words, every check passed.

What it changed (5.10.0): the refused tries of a paragraph kept as the original are saved;
«not only», «X, if not Y», «whether or not» and «no solo» are not negations; «expected to»
is a hedge; a sentence that opens with a subordinate clause or an introductory phrase joins
with «;»; and `check.py --list` keeps «Deep Q-Learning» whole (it gave «Double Deep», «Deep»
and «Learning»), lists hyphenated terms and names «non- emergency», a word a PDF's line
break split. Run 1 also showed that ordinary words in the concepts file cost a whole part:
SKILL.md now says to leave them out.

## 2i. A paper's introduction with the real model (December 25): what the checks did not see

A Markdown introduction of 488 words: five prose paragraphs and a list of three contributions
with IEEE and author-year citations, two inline formulas, 43 figures, a table and a
references section. Qwen3-4B-Base Q8_0 + HIP through llama-server, 4 CPU cores, 26 concepts.
**No detector was run.**

| Step | What happened |
|---|---|
| Rewrite (5.10.0), 6 min 51 s | 4 of 5 paragraphs and the 3 list items rewritten. The first paragraph, with three citations, stayed as the original: 3 tries «citation or formula lost or repeated» (nothing shown), 1 for «electricity price*» («the price for industrial electricity usage»), 1 for «onsite microgrid*» (really dropped), 1 for the definition «battery energy storage systems (BESS)» (the model wrote «system») |
| 12 logged tries of that paragraph | 2 broke a citation: one split a sentence and cited «[1]» after each half, one renumbered them «[1] [2] [3] [3]». **6 of 12 wrote «150 billion» for «$150 billion»** (a seventh wrote «150 billion USD»); every check passed those |
| Checks on the result (5.10.0) | 11 pairs flagged, 5 of them NEGATION and none of those a change of meaning: «cannot react» -> «cannot respond», «without lowering» -> «without reducing», «not require» -> «not rely», «ignore» -> «do not consider». Not flagged: «throughput decreases by less than 0.5%» -> «with only a 0.5% reduction in throughput». Flagged and right: «may not scale» -> «does not scale» |
| The same result through 5.11.0 | 10 pairs flagged, 2 of them NEGATION instead of 5, and the lost limit named (LIMIT); 4 flagged once the first paragraph was redone and a candidate adopted for the results paragraph |
| Paragraph 1 again (5.11.0) | passed at try 2 (36 s), «150 billion US dollars» left as the model wrote it |
| 4 candidates of the results paragraph | 119 to 133 words (the original has 125), all with «less than 0.5%»; one flagged for a dropped «may» |
| Join (`--pauses 2`) | «… energy systems and zhang et al. (2021) schedule machines», «… as follows and section 2 describes», «… consumption and between 2019 and 2023, the electricity price…» |

Reading found what no check sees: «grid outages cost U.S. manufacturers» -> «the cost of
grid failures in the United States» (who bears the cost is gone; four words, so a paragraph
to regenerate), «penalizes» -> «is proportional to» in one candidate, a sentence without a
subject («… but may not be as high for plants with flat tariff rates»), and the acronym
defined again in a list item («a joint Markov Decision Process (MDP) model»).

What it changed (5.11.0): a currency sign the model drops is put back, and a lost one is a
lost figure in `check.py` and `review.py`; a limit on a figure that is gone or new is
flagged (LIMIT); a negation that stayed with another word after it is not a flag; «about»,
«around», «nearly» before a figure, «estimated» and «imply» count as hedges, so «roughly
37%» -> «about 37%» drops nothing; a definition in the plural is found in the singular; the
refused sheet lists every concept a try lost, says when nothing else was wrong, and shows a
try that broke a citation as the model wrote it; candidates say how long they came out;
`join.py` keeps the capital of a cited author and of «Section 2», and joins «Between 2019
and 2023, …» with «;»; `check.py --list` reads only the prose that is rewritten (61 entries
-> 33 on this text: it had listed «Paris», «Total» and «Controller» from the references and
the table); and `fix.py` writes every fix down (`--log`). Replayed through 5.11.0, the 12
logged tries lose no currency sign: of the 6 that had none, the 4 with their citations in
place get it back (the other 2 are refused anyway), and «150 billion USD» stays as written.

## 2j. The same paper in Spanish and in LaTeX (December 25): figures, accents and names

The introduction of 2i written in Spanish (545 words of Markdown, five prose paragraphs and a
list of three items, 36 figures, author-year citations, «37 %» and «150 000 millones» as the
RAE writes them) and in LaTeX. Same model and machine. **No detector was run.**

| Spanish | What happened |
|---|---|
| Rewrite (5.11.0), 6 min 47 s | The first paragraph stayed as the original after 6 tries. Five had a figure «added» that was the original's in another form: «150.000», «150000», «150 mil», «37 por ciento»; three of those five had also lost a term. The results paragraph wrote «la producción es inferior en un 0.5 %» for «disminuye menos de un 0,5 %», with «1,2 MWh» two lines above; a list item came back with no accents («resolucion», «generacion», «energia electrica»), and «Martínez» as «Martinez» |
| Its checks (5.11.0) | 2 LIMIT flags, one of them right. Nothing on the decimal points, the accents, the lost % or «costo» for «coste» |
| The 6 refused tries through 5.12.0 (replayed) | None is refused for the form of a figure. 1 passes; 2 are retried for «el 95 % del año» where the original says «más del 95 %», which no check saw before; 1 copied 61%; 2 lost a term |
| Three paragraphs again, during 5.12.0's changes | No try refused for the form of a figure; one for a figure it did invent («en los cuatro años»). The first paragraph still stayed as the original: 5 of 6 tries wrote «paneles solares» for «paneles fotovoltaicos», the only thing wrong in 2, a concept too strict; with «| paneles solares» added it passed at the first try (22 s). The results paragraph kept its limit, «menos del 0,5 %», and turned «se espera que disminuyan las emisiones» into «se observó una reducción en las emisiones», which the CLAIM flag names |

| LaTeX | What happened |
|---|---|
| Rewrite, 5 min 12 s | 6 of 7 blocks rewritten; everything that is not prose byte for byte the same, the authors of «Zhang \emph{et al.}~\cite{…}» and «Hu and Chen~\cite{…}» kept, «less than 0.5\%» kept (4 tries). The first paragraph stayed as the original: 4 of 6 tries cited its first source twice, 3 of them inside one sentence («… 37 of the total … [1] and electricity prices … increased by 18.4 … [1]»). «500~kW» lost its tie, and «a joint MDP model» came back as «a joint Markov decision process (MDP) model», as in 2i |
| The 4 tries through the repair (replayed) | The 3 with both citations in one sentence keep each one once; the one with two sentences is still refused |
| The first paragraph again (5.12.0) | Passed at the first try (39 s), every figure, sign, hedge and citation in place; the log does not say whether the repair was needed |

Reading found what no check sees: «Ruiz y Navarro (2022) estudia», «un modelo PDM conjunta»,
«Los estudios en la literatura no estudian». Agreement slips more in Spanish than in English.

## 2k. A results section in Word (December 26): the same figures and another result

Five paragraphs, 374 words, 57 figures: means with their ±, a t test, p-values, a confidence
interval, percentages, units, two controllers compared. Same model and machine, 11 concepts.
**No detector was run.**

| Step | What happened |
|---|---|
| Rewrite (5.12.0, one try at a time) | 5 of 5 rewritten in 273 s, 160 s of them on the 6 tries of paragraph 1. **Paragraph 1 was accepted with a finding turned round**: «smaller but still significant (p = 0.012)» came back as «not significant but still smaller (p = 0.012)»; and «(t(29) = 14.6» as «(t = (29) = 14.6», «±» as «+/-». The other four were right when read |
| Nine errors made by hand (values swapped, «from» and «to» reversed, a rise for a fall, «more» for «less», another unit, «p =» for «p <», a lost «±», «higher than» for «lower than», a dropped «not») | 5.12.0's checks saw one, the dropped «not»; 5.13.0's see all nine |
| 5.13.0's result checks on 49 paragraphs the model had rewritten (2h to 2k, `examples/`) | 1 flagged: the one above. With no false alarm among the other 48, a try they flag is refused, not only reported. Rewrites made by hand to fool them (a sentence turned round whole, «to 11.8% from 6.3%», «5% more efficient») found six false alarms first, now fixed and kept as tests |
| Paragraph 1 again (5.13.0) | Passed at try 2 (34 s), its three statistics as they were; «smaller» came back as «marginally significant», which the CLAIM flag names |

Eight logged tries of paragraph 2, to see what the checks refuse: 2 used; 2 refused rightly
(«9 to 24 cents» for «$0.09 to $0.24», with other figures); 1 for its citation, dropped; 1 for
writing «$\$0.09$»; and **2 wrongly**, for «maximum of 1.5 cycles» where the original says
«below the limit of 1.5 cycles», a check of 5.12.0. Those three pass now («the maximum
allowed according to the manufacturer is 1.5», in the one with «$\$0.09$», is read as the limit
too). The result checks refused none, and paragraph 3's refusals were right: one had invented
«DDQN was more expensive than MILP with forecast errors between 20% and 25 percent».

Four tries at once (`HUMANIZE_SERVER=4`), 4 CPU cores, 384 tokens of one paragraph on an idle
machine: 18.2 tokens a second against 9.0 one by one. (A first measurement gave 7.0 one by one
with the tests running beside it, and is not used.) The whole section with four at once: 225 s
and 26 tries, against 273 s and 13 tries one at a time, both with other work on the machine; its
6 tries of paragraph 1 took 61 s instead of 160. No paragraph carried a flag, and all five read
right but for two softenings no check sees: «when the tariff rises from $0.09 to $0.24» -> «is
between», and battery «cycles» -> «times the battery was charged or discharged».

## 2l. Open detectors as a proxy (December 28): most see nothing in a paper's prose

Commercial detectors cannot be run from a script, so five open ones were tried on 14 English
paragraphs of 2h to 2k (an AI original, its rewrite, and the rewrite joined) with 24 abstracts of
2008 to 2016 in the same field as human controls. First, whether each tells the AI originals from
the human abstracts at all (AUC: 0.5 is a coin):

| Detector | AUC | Use here |
|---|---|---|
| openai-community/roberta-large-openai-detector (2019) | 0.50 | none |
| Fast-DetectGPT with Qwen3-0.6B-Base | 0.47 | none |
| Hello-SimpleAI/chatgpt-detector-roberta (2023) | 0.57 | none |
| TrustSafeAI/RADAR-Vicuna-7B (2023) | 0.68 | none |
| desklib/ai-text-detector-v1.01 | 0.81 | some; it flags 5 of the 24 human abstracts |

Mean AI score by the last one: human 26%, AI originals 57%, rewritten 56%, joined with `--pauses
2` 41%, joined whole 35%. In pairs: the rewrite alone changes nothing (-1 point, 95% interval -11
to +12), joining lowers it (-15, -22 to -9), and 5.10.0's rule of the «;» before «While…» and «In
this paper, …», never measured before, costs little if anything (+2, 0 to +4; it changed 3 of the
14 paragraphs). It is one detector, with 14 paragraphs of texts written for these tests: it says
nothing about Grammarly, GPTZero or Turnitin, and human abstracts score 26% on it.

## 2m. A methods section (December 28): conditions, order and frequency

Four paragraphs in Markdown, 342 words, 25 figures, four tries at once. Same model and machine.

| Step | What happened |
|---|---|
| Rewrite (5.13.0) | 4 of 4 rewritten. **«only the MILP benchmark respects the limit on the number of cycles» came back as «the MILP benchmark takes the limit … into account»**, and «updated the buffers …, unless a machine had failed, in which case the action was ignored» as «updated the buffer …. If the machine had failed the action was ignored». No check saw either. The six tries of the last paragraph were all refused for a limit that was there: «less than $\$$0.10» for «below $0.10» |
| Twelve errors made by hand (a condition inverted, «only» dropped, «before» for «after», «every 1,000 steps» for «after 1,000 steps», another month, the steps in another order…) | 5.13.0's checks saw 4; 5.14.0's see all 12 |
| 5.14.0's method checks on 44 paragraphs rewritten before | None flagged. On this section they name the two changes above |

The last paragraph again with 5.14.0: accepted in the first four tries (25 s), the prices plain and
«only the MILP benchmark enforces the limit on the number of cycles per day» kept.

## 2n. Joins that change what is said (December 28)

Read once joined, the methods section said «We compared the proposed method with two baselines
and the rule-based controller charges the battery…», which reads at first as three things
compared, and «… had ReLU activations and the Adam optimizer, with a learning rate …»; the
abstract of 2h had «… as a Markov Decision Process (MDP) model and a case study …». A comma before
«and» cures it, and has a price on the one open detector of 2l that sees anything here (18
paragraphs, 2h to 2m, the same joins with and without it):

| The comma | Paragraphs it changes | Mean AI score |
|---|---|---|
| none (5.13.0) | | 37% |
| before every new subject | 14 of 18 | 42% (+4.7 points, 95% interval +1.3 to +8.4) |
| only where the first sentence ends in something the noun can hang from | 5 of 18, all five misreadings | 37% (+0.2, -0.4 to +0.8) |

5.14.0 does the last.

## 2o. A discussion section (December 28): how much is claimed

The error types of the papers in [literature.md](literature.md), first planted by hand, then looked
for in a real section: a discussion and a conclusion, six paragraphs in Markdown, 364 words, four
tries at once. Same model and machine.

| Step | What happened |
|---|---|
| 33 errors planted from the papers' types (28 in English, 5 in Spanish) | 5.14.0 saw 12. Besides «some» -> «all» and the like, it missed units: «100 µs» -> «100 s» (the «µ» of its list was another character), «12 MW» -> «12 mW», and any unit of a figure that opens the text |
| The same with 5.15.0, written from them | All 33; none of 16 faithful rewordings flagged |
| **Twenty more errors, in other words, written after the checks and scored once** | **5.14.0 saw 5, 5.15.0 8.** This is the number to go by. «Over 60» -> «under 60», «one of the first» -> «the first» and others of the 12 missed were then added (14 of 20, no longer a test) |
| 202 sentence pairs of eleven earlier rewrites | One flagged by SCOPE: «fundamentally reshaped» -> «dramatically altered» |
| Run 1 (tries ranked by 5.14.0), read whole | Seven errors: «energy costs» -> «energy usage», «operators must be able to override» -> «should», degradation that «could offset part of the savings after roughly five years» -> «may lead to partial savings after 5 years» (two), «some machines» -> «machines», «all four seasons» -> «all seasons», «describe» -> «conclude». 5.14.0 names one, 5.15.0 four |
| Run 2 (ranked by a first version of the new checks) | Seven: «most of the weeks» -> «almost all», «costs» -> «consumption», «must» -> «should», «could» -> «would», «usually … within 1%» -> «always», «reduced the energy cost by 12.4%» -> «was 12.4% less expensive», «performance under real-time prices is still unknown» -> «not to real-time prices yet». 5.14.0 names three, 5.15.0 six |
| Run 3 (ranked by 5.15.0 as released) | Three: «roughly» gone and a controller «often ignored» that «can hardly reduce any cost» -> «not followed at all» and «cannot», which both name, and the «must» of «must be able to override» gone, which neither does |

The measures («cost», «consumption»), «almost all» and «offset» were written from runs 1 and 2, so
only run 3 tests them on tries they had not seen. Fewer errors in run 3 is what the ranking is for, but
three runs of one text cannot show that it is the cause.

An inference model was the other way to find these (Beauchemin and Khoury, 2026). `cross-encoder/nli-deberta-v3-base`,
both directions, contradiction over 0.5: 16 of the 28 English planted errors, none of the 14
faithful English rewordings, and **none of 123 real sentence pairs**, among them run 1's seven errors
(0.00 for the degradation that «may lead to partial savings») and 2k's «not significant but still
smaller» (0.46). It sees antonyms and swapped numbers, and not modality, causes, measures or units.
It would add 700 MB and PyTorch to a skill that needs only Python, so it is not in.

## 2p. The two detectors that lead a scientific benchmark (December 28)

SciDet-Bench puts LLM-DetectAIve and Desklib Academic first of 27 on papers, with every threshold set
on human papers. The same 24 human abstracts of 2008–2016 as in 2l, 18 paragraphs of 2h to 2m, each
detector as downloaded:

| Detector | AUC, AI originals against human (95% interval) | Human abstracts called AI | AI originals | Rewritten and joined |
|---|---|---|---|---|
| desklib/ai-text-detector-v1.01 (General) | 0.79 (0.64 to 0.93) | 5 of 24 | 10 of 18 | 6 of 18 |
| desklib/ai-text-detector-academic-v1.01 | 0.48 (0.31 to 0.66) | **18 of 24** | 17 of 18 | 16 of 18 |
| raj-tomar001/LLM-DetectAIve_deberta-base, not «human-written» | 0.28 (0.12 to 0.45) | **24 of 24** | 18 of 18 | 15 of 18 |

The Academic one was scored again with the code of its own page, with the same results. If at most one of
the 24 human abstracts may be flagged, the three find 0, 1 and 1 of the 18 AI originals. The benchmark's
figures are for whole arXiv paragraphs by other models, and ours is a small set: 24 abstracts of 177 words
on average against paragraphs of 85, all in one field, so length plays a part. What it does show is that
a detector with a good place in a benchmark can still be useless on your texts with the threshold it
comes with.

## 3. Why a base model

Xu et al. (2026), *Base Models Look Human To AI Detectors*
([arXiv:2605.19516](https://arxiv.org/abs/2605.19516)): on GPTZero and Pangram, text from
Llama3-8B **base** scored 96.7% and 98.8% human; text from its chat version, 30.3% and
17.1%. Detectors mostly recognize the fingerprint of chat training. Their method, HIP,
fine-tunes a base model to paraphrase; this repo uses their adapter for Qwen3-4B-Base.

Our measurements point the same way: rewriting with chat models never went below 64%, and
every fix made by a chat model raised the score.

| Fixes | Grammarly |
|---|---|
| Dragon Ball, `rewrite.py` + join, no fixes | 8% |
| Same with 16 fixes before joining | 10% |
| Two passes of `rewrite.py` + 19 fixes, no joining | 91% |

That's why the recipe fixes only the culprit word, by hand, and before joining.

## 4. What was tried and didn't work

So nobody repeats it. All with full essays, in Grammarly:

| Attempt | Grammarly |
|---|---|
| Rewrite with a chat model following style rules | 75% |
| Full rewrite with a chat model, without typical AI phrases | 100% |
| Rewrite sentence by sentence with a chat model, guided by a local detector | 67% |
| Reorganize the essay structure with a chat model | 92% |
| One pass of `rewrite.py`, no joining | 77% and 84% |

Adding typos and dropping accents also lowered the score (4% at best), but it leaves
visible errors, and joining sentences gets there without them.

## 5. Other detectors

Fourth essay, the `--pauses 2` version, before selection (section 2c has the final one).
Every detector was checked in the same session with two controls: human texts (a 1914
prologue by Miguel de Unamuno, and the author's own chat messages, typos included) and the
AI original.

| Detector | Human controls | AI original | **Final** | Valid? |
|---|---|---|---|---|
| **GPTZero** (free account, first 10,000 characters) | — | 37% AI · 32% mixed · 31% human | **0% AI · 1% mixed · 99% human** | yes |
| **ZeroGPT** | 0% and 0% | 44.9% | **49.8%** | yes; 0% after selection (section 2c) |
| QuillBot | 0% | 0% | 0% | no: it does not flag the AI original |
| GPTZero, from a browser after ~6 scans | 100% AI (Unamuno and the author's messages) | 100% | 100% | no: throttled, it flags everything |

The last row is why every session needs controls: without them, a throttled detector
reads as "the new version is worse".

- **CleverHumanizer** disagrees with Grammarly: rank correlation of 0.47 across 16 texts
  measured on both. It gave 5% AI to a joined essay Grammarly scored at 69%, and tends to
  extremes (~5% or ~78%).
- **Grammarly's in-editor detector**, on a free account, shows 20% for any text: it's a
  sample number, not a measurement.

## 6. Limits

- Four essays in Spanish and two in English (section 2d). We don't yet know how well it
  carries over to emails, marketing or technical writing, and GPTZero's English model
  is not passed.
- `tells.py` (3.2.0) and the English joining changes of 3.2.0 and 3.3.0 are not measured
  against any detector yet. Section 4 is why they find and never fix: a chat-model
  rewrite without the typical AI phrases still scored 100% in Grammarly.
- ZeroGPT passes only with selection (section 2c), which costs model runs and a person's reading.
- One scan per version. Differences of a few points may be noise.
- Detectors change; this is a snapshot of October 2026.
