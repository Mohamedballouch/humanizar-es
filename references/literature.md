# What the literature says (scan of December 28, 2026)

Twelve papers on the three things this skill depends on: why base-model rewriting reads as human,
what rewriting does to the meaning, and how far AI detectors can be trusted on academic prose. Each
is told as WHY (the problem), HOW (the method) and WHAT (the finding), and then what it changed
here. Every reference was found by title in OpenAlex. The first nine were read in full; of the last
three, the pages with the method, results and limitations. All but Park, Karr and Al Ali are preprints.

## Rewriting and detection

**Base Models Look Human To AI Detectors.** Xu et al., 2026, [arXiv:2605.19516](https://arxiv.org/abs/2605.19516)
- WHY: detectors are sold as telling AI from human text; what they respond to is unclear.
- HOW: base and chat versions of one model scored by GPTZero and Pangram; HIP, a base model lightly
  tuned to paraphrase, applied up to ten times.
- WHAT: base Llama-3-8B reads 96.7% and 98.8% human, its chat version 30.3% and 17.1%. Meaning
  wears away with each round, figures first.

**Agents Can Use Base Models to Evade AI Detection.** Dhingra and Pruthi, 2026, [arXiv:2609.31876](https://arxiv.org/abs/2609.31876)
- WHY: rounds of paraphrase drift from the source.
- HOW: an agent stitches the text from spans a base model writes (HALO).
- WHAT: Pangram's detection falls from 77% to 24%, at up to 30 times the cost. Larger base models
  evade better.

**SciDet-Bench.** Cai et al., 2026, [arXiv:2612.35160](https://arxiv.org/abs/2612.35160)
- WHY: detectors are tested on essays and news, not on papers.
- HOW: 27 public detectors, arXiv paragraphs from before 2021 and six humanizers, every threshold
  set for 5% false positives on human text of the same kind.
- WHAT: three detectors pass 50% recall (LLM-DetectAIve 72.5%, Desklib Academic 64.0%, Desklib
  General 50.1%). With thresholds borrowed from another corpus, false positives go from 0% to 96.6%.

**Attacking Only Half the Data.** Shill and Nandi, 2026, [arXiv:2610.18151](https://arxiv.org/abs/2610.18151)
- WHY: robustness tests alter the AI text and never the human one.
- HOW: the same edits on both sides, nine detectors, two corpora.
- WHAT: no gain in a detector's score survives the two-sided test, and altered human text is flagged
  up to 100% of the time. RADAR flags 61% of 50-word human texts.

## Who gets flagged

**Style as a Confound.** Park, Jeong and Kim, EMNLP 2026 Industry, [arXiv:2608.26710](https://arxiv.org/abs/2608.26710)
- WHY: does a detector see authorship, or style?
- HOW: 135,389 manuscripts by non-native authors, before and after a professional human edit; 13 detectors.
- WHAT: false positives go from 0% to 100% depending on the detector, and the same human edit pushes
  some up and others down.

**Why AI Detection Fails for Academic Integrity.** Karr et al., 2026, [arXiv:2608.11256](https://arxiv.org/abs/2608.11256)
- WHY: universities act on these scores.
- HOW: 642 abstracts, as published, polished by a chat model, and passed through a humanizer.
- WHAT: none of the 2013–15 abstracts is flagged. A light polish with a chat model gets 64–80% flagged by
  Pangram and 38–49% by GPTZero; after a commercial humanizer, under 4%. Nobody checked whether the
  humanized abstracts still said the same.

**Different Time, Different Language.** Al Ali, Helcl and Libovický, EACL 2026 SRW, [arXiv:2602.05769](https://arxiv.org/abs/2602.05769)
- WHY: the known bias against non-native writers was measured in 2023, in English.
- HOW: Czech essays by native and non-native writers, three families of detectors.
- WHAT: no systematic bias in Czech, and 23.1% false positives on the 2023 English essays where the
  mean was 61.3%. Their own classifiers, though, flag 35% to 80% of human thesis abstracts.

## Does it still say the same?

**Humanized but Still True?** Wang, Zhu and Chen, 2026, [arXiv:2611.00359](https://arxiv.org/abs/2611.00359)
- WHY: humanizers are compared by evasion alone.
- HOW: a pre-registered audit of 11 commercial tools and an open one: numbers, names, quotations.
- WHAT: every commercial tool altered at least one in 35–65% of the 20 documents that had any, and none kept more than 4 of
  15 quotations word for word. Evading better did not reliably mean keeping less (ρ = −0.46, 95% CI
  −0.65 to 0.08).

**Same Change, Different Meaning.** Kaliutau, 2026, [arXiv:2611.37726](https://arxiv.org/abs/2611.37726)
- WHY: one word can change what an author commits to: «often», «roughly», «some».
- HOW: such changes planted in passages, with the text around them reworded or not; four LLM judges.
- WHAT: judges let the change pass 23.3 to 60.0 points more often when the rest was reworded too. A
  short checklist of commitments cut that by 24.0 to 76.0 points.

**Unrelated Is Not Opposed.** Beauchemin and Khoury, 2026, [arXiv:2612.31726](https://arxiv.org/abs/2612.31726)
- WHY: similarity scores rate «rose» and «fell» as nearly the same.
- HOW: an inference (NLI) model's probability of contradiction, added to the similarity.
- WHAT: accepted contradictions fall from 313 of 712 to 20 with an off-the-shelf model, which also
  takes 74.7% of sibling words («cat» for «dog») for opposites.

**Symbolic Augmentation.** Zhang, 2026, [arXiv:2607.16212](https://arxiv.org/abs/2607.16212)
- WHY: checkers miss the errors that matter in science: units, scale, relations, unsupported claims.
- HOW: a taxonomy of those errors and symbolic checks for them.
- WHAT: of 290 relational errors, 50.3% flip a comparator or a finding, 36.6% tie a value to the wrong
  thing and 12.8% change it or its condition. Asked whether 95 °C and 368.15 K are the same, trained
  checkers are right 16% to 36.5% of the time, and large language models 71% to 83%.

**CondRelBench.** Anuyah et al., 2026, [arXiv:2611.18620](https://arxiv.org/abs/2611.18620)
- WHY: a finding holds under a condition («only among BRCA1 carriers»), and models drop it.
- HOW: 37,268 synthetic, 6,961 PubMed and 7,883 Reddit claims with the condition kept, changed,
  removed or contradicted.
- WHAT: models that recognize the finding still accept it without its condition. Good scores on
  synthetic text do not carry over (BioBERT: 0.99 there, 0.88 on PubMed, 0.53 on Reddit).

## Together

**Common WHY.** The usual number, an evasion or a similarity score, does not show whether the text
still says what its author said, nor who wrote it.

**Divergent HOW.** The rewriting side paraphrases in rounds (Xu) or stitches (Dhingra). The checking side
counts facts (Wang), applies symbolic rules (Zhang), asks an inference model (Beauchemin), or gives
a reader a checklist (Kaliutau). The detector side recalibrates (Cai), compares both sides (Shill) or
follows the same text through a human edit (Park).

**Strongest WHAT.** Park, for its size and its real edits; Wang, pre-registered, for what
humanizers do to facts. The weakest link is ours too: most fidelity studies plant errors, and real
rewrites make others.

**Unresolved.** None of the twelve measures both detection and fidelity (conditions, commitments,
who each value belongs to) on scientific papers rewritten by a base model. This repo does it on a
handful of sections ([evidence.md](evidence.md) §2h to §2p), far too few to settle it.

## What it changed here

| Finding | In the skill |
|---|---|
| One word changes a commitment, and rewording hides it (Kaliutau) | SCOPE: how much, how binding, what causes what. Each sentence beside its original, and the checklist in step 6 |
| A causal claim made of a correlation spreads: 81% of the news stories had one when the press release did (Sumner et al., 2014, [doi:10.1136/bmj.g7015](https://doi.org/10.1136/bmj.g7015); abstract read, on PubMed) | SCOPE «associated with» -> «causes» |
| Units, scale and comparators (Zhang) | More units, with their prefix, case and divisor («nM», «nm», «mAh/g»); «over 60» -> «under 60» is refused |
| Quotations are what humanizers change most (Wang) | A quotation reworded or without its marks fails `check.py` and is flagged as QUOTE |
| An inference model finds contradictions (Beauchemin) | Tried and left out: on real rewrites it saw none of the errors (evidence §2o) |
| Thresholds do not travel, and the best detectors are not safe by default (Cai) | Measured: two of them call most human abstracts AI (evidence §2p) |
| A light polish with a chat model is itself flagged (Karr) | One more reason for fixing single words by hand |
| Findings lose their condition (Anuyah) | Only in part: METHOD sees «only», «unless» and «except», not «in elderly patients» |
