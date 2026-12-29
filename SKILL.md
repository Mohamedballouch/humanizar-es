---
name: humanize-research
description: Rewrites AI-generated text and research papers (English or Spanish) so AI detectors read it as human, saying exactly the same thing: every figure, citation and quotation kept. A local base model without chat training (Qwen3-4B-Base + HIP, llama.cpp) rewrites each paragraph; scripts guard fidelity (concepts, figures, quotes, references, links, LaTeX placeholders), rebuild the rhythm (join.py --pauses 2), flag AI tells (tells.py) and select candidates for what a detector still flags. Measured at 0% in Grammarly, 0% in ZeroGPT and 0% AI in GPTZero on a test essay. Takes text, Markdown, LaTeX papers, Word theses and reports (.docx) and PDF (convert.py). Use when asked to "humanize" text or a paper, "make it not detectable as AI", "pass Grammarly/GPTZero/Turnitin", "remove AI tells", or in Spanish "humaniza este texto", "que no lo detecte el detector de IA".
metadata:
  version: "5.15.1"
  languages: en, es
  evidence: references/evidence.md
---

# Humanize AI text and research papers

You receive a text written with AI and give it back **saying exactly the same thing**, but
without AI detectors (Grammarly, GPTZero, ZeroGPT, Originality.ai, Turnitin) recognizing it
as AI. A local **base** model (Qwen3-4B-Base with the HIP adapter, run by llama.cpp) does the
rewriting; you prepare the text, review with fixes of one to three words, have the user
measure, and select among candidates. The rewriting runs on the computer (you still read the
text, as you read everything in this session). The first time, check the installation
(step 4). Talk to the user in their language.

In the commands, `<skill>` is the folder containing this `SKILL.md`. Texts go in the
user's working folder, not inside the skill. Use the original's extension in every name
(`00-original.md`, `02-final.tex`). **On Windows** type `python` (or `py`) where it says
`python3`; everything else is the same. No key or account is needed.

## Before rewriting

### 1. Save the original untouched

If the text came through chat, write it to `00-original.txt`, with paragraphs separated by
a blank line. Leave out a chat model's wrapper around the text («Certainly! Here is…», "I
hope this helps", "Let me know if…"): it is not part of the text. Never overwrite the
original. Markdown is fine: code, tables, headings and quotations are kept as they are, and
a list is rewritten item by item with its markers (short items stay as they are). A
**References / Bibliography / Referencias** section is never rewritten, in text and
Markdown as in LaTeX: everything from that heading to the next heading of its level, an
appendix or a new chapter is copied byte for byte. Acronym definitions («Markov Decision
Process (MDP)») are found and kept like concepts: a rewrite that keeps «MDP» and drops its
long form is refused.

**A paper in LaTeX** (journal or conference): copy the main `.tex` to `00-original.tex` in
the paper's folder (where its figures and `.bib` live) and use `.tex` names in every step
(`01-rewritten.tex`, `02-final.tex`). Only the prose is rewritten: the preamble, sections,
equations, figures, tables, algorithms, theorems, captions, comments and bibliography stay
byte for byte, and inside a paragraph math, `\cite`, `\ref`, footnotes and every other command
become placeholders `[1]`, `[2]`… that the rewrite must keep. Papers split into several
files (`\input{intro}`) are done one file at a time.

**A thesis or a report in Word** (`.docx`): copy it to `00-original.docx` and use `.docx`
names in every step (`01-rewritten.docx`, `02-final.docx`). Only the prose paragraphs of the
body are rewritten; headings, captions, the table of contents, the bibliography (by style,
after a «References» heading or bold line, or a citation manager's field), quotations and
code (by style), equations, tables, text boxes, footnotes, headers, images and styles stay
byte for byte. Inside a paragraph, words in italics or bold, citation fields (Zotero,
Mendeley, EndNote), cross-references, links, equations and footnote marks become
placeholders `[1]`, `[2]`… that the rewrite must keep. Paragraphs with **tracked changes or
comments are left as they are** (`rewrite.py` says how many): if they should be rewritten,
have the user accept the changes and resolve the comments first. Footnote text is not
rewritten. If `rewrite.py` names paragraphs with a quarter or more of their words in a
formatting of their own (a size or colour set by hand on pasted text), those words stay as
they are: ask whether it is deliberate, and if not, the user clears the direct formatting in
Word (Ctrl+Space) before you run it again.

**A PDF**, only when there is no source (ask for the `.tex` or the Word file first: it is
always the better input):

```bash
python3 <skill>/scripts/convert.py paper.pdf -o 00-original.md
```

It joins each paragraph's lines, undoes hyphenation, drops page numbers and running
headers, and fences equations, table cells and references so they are kept. It prints how
many figures it read; if it warns that a figure of the PDF is not in the text, fix that
first. **Read `00-original.md` with the user before going on**: an extracted text can carry
broken lines or table cells as prose. The PDF made back at the end has the same words in a
plain layout, not the original's.

**Citations** reach the model as placeholders in every format: `\cite` in LaTeX, a citation
field in Word, and in text and Markdown «(Smith et al., 2020; Lee, 2019)», «[12], [14]–[16]»,
footnote marks and inline math `$…$`. A narrative citation («Wang (2021) reports») stays
words, since it is part of the sentence; its author is required like a concept and its
year like any figure, so a try that drops either is not used.

### 2. Ask what it's for

If it's graded academic work, or work where AI use must be disclosed, say so before going
on (see *Responsible use*). For a paper going to a journal or a conference, ask whether the
venue's policy allows AI-assisted writing and what it asks authors to disclose: most allow
it with disclosure, some forbid it, and rewriting does not change what has to be disclosed.

### 3. List what must not be lost

Build `concepts.txt` with the user: **full** proper names, titles, terms, figures, dates
and the negations an idea rests on. One per line, variants with `|`, `*` for prefixes:

```text
Microsoft Teams | Teams
two or three days | 2 or 3 days
commut*
```

To start: `python3 <skill>/scripts/check.py 00-original.txt --list`. It lists names and
terms of art whole («Deep Q-Learning», «COVID-19»), hyphenated terms («decision-making») and
acronyms, and names the words split by a hyphen and a space («non- emergency», a PDF's line
break): ask the user whether to join those in the original before going on. It reads only
the prose that will be rewritten: a name that appears only in a heading, a table, a
quotation or the references cannot be lost, and is not listed.

**Leave out ordinary words** («framework», «improve», «maintain»): the model rightly puts
synonyms for them, and a try that says «approach» for «framework» is refused, so a paragraph
can stay as the original for nothing (a real abstract did, in every try). If such a word
matters, list the synonyms that keep the meaning with `|`. Keep the hedges a claim rests on
(«expect*» for «is expected to»): a real try turned it into «will reduce».

## Rewrite with the base model

### Why it works (read this so you don't sabotage it)

1. **Detectors recognize the fingerprint of chat training.** Everything a chat model
   writes carries it, **including you**. So never rewrite the text yourself
   or "improve" sentences: every sentence you write puts the fingerprint back. (The one
   exception is step 4a, on request: you edit the slop out *before* the base model, which
   then rewrites every sentence, yours included.) `rewrite.py` does the
   rewriting with a **base** model (no chat training).
2. **Grammarly recognizes rhythm**: sentences of even length, each with its own period.
   `join.py` rebuilds it in blocks of uneven length, the way people write.
3. **Both steps are needed.** Measured: `rewrite.py` alone 84%; joining alone 57%; both 8%.
4. **Copied stretches of the original are AI text.** Never paste a sentence of the
   original back, and never fix more than three words by hand: regenerate instead
   (`--only`). Measured: 3% with bigger hand fixes, 0% after regenerating.
5. **ZeroGPT scores sentence by sentence and weighs by words.** One textbook clause inside
   a long joined sentence flags the whole sentence, so rhythm alone can make ZeroGPT worse
   (34% → 52% on a test essay). What fixes it is **selection**: the base model gives a
   different version each run, so regenerate the flagged paragraphs as candidates and keep
   the one that passes, measured in the whole document (step 9). That essay ended at 0% in
   ZeroGPT, Grammarly and GPTZero at once.
6. **Stock openings come from the original.** The model starts each paragraph with the
   original's first two words; if they are «Uno de los problemas…» or «Aristóteles
   distingue…», it rebuilds the stock sentence. `--lead "Desde la"` gives it another start.
   In English, a paragraph that opens with a filler ("Moreover,", "Additionally,") leads
   with the words after it automatically.
7. **Stock phrases come through from the original too.** The base model paraphrases what
   it reads, so «plays a crucial role», "not only… but also", "Furthermore," or a dash in
   every sentence can survive. `tells.py` finds them with the catalog of Wikipedia's
   *Signs of AI writing* (as ranked by github.com/blader/humanizer) and names the
   paragraphs to regenerate. It finds; it never fixes: fixing them yourself puts the
   fingerprint back (rule 1). Not measured against detectors yet: it targets what readers
   notice and it ranks candidates.

### 4. Check the installation (once)

Run `python3 <skill>/scripts/install_model.py`: if everything is there it verifies it, says
"Ready" and rewrites one test sentence (10–60 s), so a llama.cpp that cannot run the model
fails here with its error; if something is missing, it says so.

1. **llama.cpp**: if missing, macOS and Linux `brew install llama.cpp`; Windows
   `winget install llama.cpp`. On Windows `rewrite.py` also looks in winget's folder, so no
   new terminal is needed; if it lives elsewhere, `HUMANIZE_LLAMA` holds the path to the
   `.exe`. **Without brew or winget** (a Linux server, a cloud or sandboxed session),
   `python3 <skill>/scripts/install_model.py --build-llama` clones llama.cpp and builds it
   from source into the model folder, where `rewrite.py` finds it. It needs git, cmake and a
   C++ compiler (it says which are missing) and takes about 10 minutes on 4 cores: ask
   first, and run it in the background if your environment cuts long commands. If a script
   stops with «seems to be built for another CPU» (a cloud session that woke up on another
   machine), run the same line again: it builds it again.
2. **The model** (`Qwen3-4B-Base.Q8_0.gguf` and `hip-qwen3-4b-base.gguf`): if missing,
   **ask permission** (~4.6 GB) and let `install_model.py` download it. If the user already
   has Qwen3-4B-Base as a `.gguf` (any quantization), set `HUMANIZE_BASE_MODEL` to that file
   instead: only the 280 MB adapter is downloaded, and the installer refuses a file that is
   not Qwen3-4B and warns if it is the chat model. A Hugging Face folder (`.safetensors`)
   is converted first with llama.cpp's `convert_hf_to_gguf.py`. A bigger base model
   (Qwen3-8B-Base) needs its own adapter too: `HUMANIZE_BASE_MODEL` and `HUMANIZE_ADAPTER`
   (README, «A bigger model»); it is not measured, and the paper finds little gain over 4B. It needs network
   access. If the download is cut, run it again: it resumes.
3. **A network that refuses a host.** If the installer says a host or the network refused
   the download, retrying will not help: a firewall or the sandbox's network policy blocks
   it (a 407 means the proxy wants a login). Tell the user the hosts it names (for the model, huggingface.co and the
   download host under hf.co it sends the file from; for the adapter, github.com and
   release-assets.githubusercontent.com; for `--build-llama`, github.com) and that they
   allow them in that network's settings (in a cloud session, the environment's network
   access), or offer the ways around it the message lists. Until the model runs, do not
   stand in by rewriting the text yourself (see *Don't*).

Python 3.9+ is enough: the scripts need no packages.

### 4a. Clean the slop first (only on request, English only)

Run this step only when the user asks for it ("clean it first", "remove the AI slop before
the model"). It is **not measured**: say so, and suggest the A/B test in
`references/detectors.md` so they find out whether it helps. For a Spanish text, say it is
English only and go on to step 5.

```bash
python3 <skill>/scripts/clean.py export 00-original.txt -o 00-slop.txt
```

Edit `00-slop.txt` following `references/slop-patterns.md`: change **only the sentences
that carry a pattern** (stock phrases, "not just… but", inflated significance, filler
openers, dashes everywhere, chatbot residue…) and leave every other sentence word for word.
Keep the `=== n ===` lines, every figure, term, negation, quotation and LaTeX placeholder, and
the paragraphs as they are. Then the gate:

```bash
python3 <skill>/scripts/clean.py import 00-original.txt 00-slop.txt -o 00-clean.txt --concepts concepts.txt
```

It writes `00-clean.txt` only if nothing changed but slop: no figure lost or added, no concept
lost, quotations and placeholders intact, at most half of any paragraph's words and a third of
the whole text's edited. Otherwise it writes nothing and lists the problems. Either way it prints each sentence
you changed beside the one it replaced: **read every pair** for a claim made stronger or
weaker («addressing» -> «solved», a dropped «often»), which no check can see, and put the
original's strength back. Narrow the edits and import again. Then **step 5 rewrites `00-clean.txt`**
instead of the original, and steps 6 and 8 still compare against `00-original.txt`.

### 5. Rewrite with the local model

Tell the user: about 30 seconds per paragraph on an M4 Mac, 1 to 3 minutes on an older PC;
on the CPU, free. With a GPU, `HUMANIZE_GPU=1` (set before the session starts) runs it
there, much faster; `install_model.py` says whether llama.cpp sees the GPU. For a thesis or
any long run, suggest `HUMANIZE_SERVER=1` too: the model is loaded once, in llama.cpp's own
server on 127.0.0.1, instead of once per try (on 4 CPU cores a try's overhead fell from 6.5 s
to 0.1–3 s, about a fifth of each try; more with a GPU). `HUMANIZE_SERVER=4` writes four
tries of a paragraph at once, twice as fast as one by one on 4 cores, and keeps the most
faithful of those that pass: best for a paper full of terms and figures, where first tries
are often refused (about 2 GB more memory: not on a computer with 8 GB). Like the GPU, it is the user's
setting; without `llama-server`, or if it stops, the tries run as before. If your
environment cuts long commands, run it in the background and read its output: `rewrite.py`
saves the file after every paragraph and prints its progress. A thesis or a long report
takes hours on a CPU: if the run stops, `--resume` keeps every paragraph already rewritten
and redoes only the rest. A thesis split into chapter files (`\input{ch2}`) is done one
file at a time, each with its own `00-original`.

```bash
python3 <skill>/scripts/rewrite.py 00-original.txt -o 01-rewritten.txt --concepts concepts.txt
```

At the end it reports which paragraphs it left as the original and the concept they kept
losing (check its spelling in `concepts.txt`), and which ones copied long stretches of the
original in every try. What each refused try wrote is saved in `01-rewritten.txt.refused.md`
as the run goes (in a long one, read it before the end: a concept that is too strict costs
every paragraph that has it),
with **every** concept it lost (the report names only one per try) and whether anything else
was wrong with it: read it to tell a concept really lost (a hedge dropped, «effectiveness»
turned into «efficiency») from an ordinary word the model put a faithful synonym for, and
change the concepts file, not the text; never paste a refused try in. The run names the
concepts that were the only thing wrong in a try: those keep the original there. A try
refused for a citation or a formula is shown with its `[n]` as the model wrote them (one
repeated in two sentences, or renumbered): nothing to change in the concepts for those;
more `--tries` gets past them. A citation repeated inside one sentence is repaired. Rerun only those paragraphs, with more `--tries`. A **long
paragraph** (over 150 words, like an abstract) that fails every try is redone on its own in
runs of whole sentences, each guarded, and put back as **one** paragraph; for a shorter one
that keeps losing terms, `--only 3 --max-words 100` does the same. A try that adds markup
the original lacks (a stray `$`, `*` or `\`) is used only when every try does, and the report
names the symbols to delete. Never split it into paragraphs yourself: the
rewrite keeps the original's paragraphs, and `check.py` fails when their number changes. A try that drops a
figure (a year, an amount, a percentage) is retried; if every try does, the closest is kept
and the report names the figure to put back: that is a one-word fix. A currency sign the
model dropped («$150 billion» came back as «150 billion» in 6 of 12 logged tries) is put
back, as the `%` is, unless the currency came back in words («150 billion dollars»). So is
the original's way of writing each figure («18.4» -> «18,4», «150 mil» -> «150 000», «37%»
-> «37 %»), its spelling («optimisation», «costo» for «coste»), the accents of names and of
«-ción», the unbreakable space of «500~kW», and an acronym the model defines again. A try that turns a limit into a value («less than 0.5%» -> «0.5%») or writes
Spanish without accents is retried; if every try does it, the closest is kept and the report
says what to put back. A try that keeps every figure and changes the result is never used:
another unit («2 ms» -> «2 s»), a rise for a fall («reduced the cost by 4.2%» -> «increased»),
two values that changed places («$3,768 for DDQN and $4,021 for MILP»), a finding on the other
side of «significant» («smaller but still significant (p = 0.012)» came back as «not
significant but still smaller»). Statistics in brackets («(t(29) = 14.6, p < 0.001)») are
locked, as citations are. A try that changes a
URL, a link or `inline code` is never used. List items are reported as `3.2` (paragraph 3,
item 2); `--only` takes the paragraph number.

### 6. Review and fix, BEFORE joining (blocking)

```bash
python3 <skill>/scripts/check.py 00-original.txt 01-rewritten.txt --concepts concepts.txt
```

Besides concepts and negations, it lists the figures of the original missing from the
rewrite: put each one back (a one-word fix) unless it was written out on purpose. A figure
keeps its minus sign («-0.7» that became «0.7» is a lost figure: the result flipped). It
also lists words switched between British and American spelling («optimization» ->
«optimisation») or between Spain's and America's («coste» -> «costo»), and words that lost
their accent («energía» -> «energia»): put the original's back, one word each. Where one
accent is gone, read the rest of the sentence for others: the model drops them all at once.
It fails if the number of paragraphs changed.

Then scan it for tells of AI writing:

```bash
python3 <skill>/scripts/tells.py 00-original.txt 01-rewritten.txt
```

It scores every paragraph (3 = strong tell, 2 = stock word, 1 = weak alone) and prints the
`--only` command for those worth regenerating (one strong tell, two stock words, or 6
points), with a `--lead` when the paragraph opens with a stock connector. One stock word, a
dash or a list of three alone is ordinary human prose: leave it. Regenerate them as candidates (step 9) rather than fixing them: a tell
is never one of your one-to-three-word fixes. In English, do this before delivering; in
Spanish, when the user wants the text to read less like AI, not only to pass a detector.
It also lists **formatting tells** (a bold label on every list item, bold sprinkled in
prose, emojis in headings and lists, arrows, Title Case Headings): those you may fix by
hand, with the user's agreement, because removing markup adds no words.

Then **compare every paragraph of `01-rewritten.txt` with the original**, sentence by
sentence, with the review sheet:

```bash
python3 <skill>/scripts/review.py 00-original.txt 01-rewritten.txt --concepts concepts.txt -o 01-review.md
```

It puts each sentence of the original beside what the rewrite made of it (merges, splits,
drops and additions included) and flags the pairs where meaning most often changes: a
figure lost or added (or its currency sign lost), a negation added («made after» ->
«generated without having seen»; phrases that negate nothing, «not only», «X, if not Y»,
«no solo», «sin embargo», are not counted, nor a negation that stayed with another word
after it, «cannot react» -> «cannot respond»), a limit on a figure gone or new («decreases
by less than 0.5%» -> «only a 0.5% reduction», in a real run), **another result with the
same figures** (RESULT: a unit, a rise for a fall, significant or not, two values or the names
around them that changed places; «p < 0.001» -> «p = 0.001» is a LIMIT), **another
procedure** (METHOD: an «only» or an «unless» gone, «before» for «after», «every 1,000 steps»
that is once, another month, the steps in another order; a real run dropped the «only» of
«only the MILP benchmark respects the limit»), **another scope** (SCOPE: «some» -> «all»,
«usually» -> «always», «must» -> «should», «associated with» -> «causes», «energy costs» ->
«energy consumption», «one of the first» -> «the first»; real runs did three of these), a
quotation reworded or without its marks (QUOTE), a claim made firmer (a hedge like «may» dropped, «significant» or «demonstrates» added), a
concept or an acronym's definition missing, a sentence dropped or added, a pair with
little in common, a pair copied word for word. On four real runs of a journal abstract it
flagged every error but a garbled sentence and a role swap, so **read every pair**,
flagged first. The flags are word lists: of twenty errors written to test them, they saw
eight. For each sentence, ask what a flag cannot:

1. Is it about the same thing, and is each value still the same thing's?
2. Under the same conditions (who, where, when, with what)?
3. As sure as the author: «may», «roughly», «in our data»?
4. As much, as often, as binding: some, most, all; can, should, must?
5. Is a cause a cause, and an association an association?
6. Does what works against something still work against it? («Battery degradation could offset
   part of the savings» came back as «may lead to partial savings».)

Changes of one word are the ones a reader approves, the more so when the rest of the paragraph
was reworded too, and here all of it is ([literature](references/literature.md)). Compare each
sentence with its own original, not the paragraph as a whole. A flagged pair of a paragraph
rewritten in parts names the `--part` command that redoes it. Typical slips:

- a changed detail ("many" → "the majority"; "physical office" → "fixed schedule");
- an inverted or overstated idea ("were forced to work from home" where it said "split
  their time"; «renunciar al pragmatismo» for «resignarse al pragmatismo»);
- wrong gender, number or date («siglo X»; «Ruiz y Navarro (2022) estudia», «un modelo
  conjunta»: Spanish agreement slips more than English);
- a lost `%` written in words ("sixty percent" → "60"), a typo or a dropped accent;
- a sentence that doesn't make sense.

Show the list to the user and fix **only the minimal culprit word or phrase**. Make each
fix with `fix.py`, in every format: it refuses a fix of more than three words or one that
would move a placeholder, keeps the parts record true, and writes the fix down, so the list
of fixes you hand over in step 8 does not depend on your memory of a long run (`--log`
prints it). In a Word file `--show` prints the paragraph as it sees it, with what each
`[n]` stands for:

```bash
python3 <skill>/scripts/fix.py 01-rewritten.docx 4 "the majority" "many"
python3 <skill>/scripts/fix.py 01-rewritten.docx --log
```
 Don't rewrite whole sentences or polish style: every
word you add raises the detector score (in testing, 16 fixes moved an essay from 8% to
10%). If it's just different but says the same thing, leave it.

**A fix is one to three words.** If a paragraph needs more — a garbled or inverted
sentence, an invented quote, a lost sentence — **don't write it and don't paste the
original's sentence back** (that is AI text again): redo that paragraph from the original
with the model and review it again:

```bash
python3 <skill>/scripts/rewrite.py 00-original.txt -o 01-rewritten.txt --concepts concepts.txt --only 6,11
```

`--only` keeps the other paragraphs and their fixes. A paragraph rewritten **in parts** (the
run printed `paragraph 1, part 3: «…»`) is redone one part at a time: `--only 1 --part 3`
regenerates only that part and keeps the others and their fixes; a 300-word abstract then
costs one part's minutes, not the whole paragraph's. Add `--candidates 4` to get several
versions of that part, each saved as the whole paragraph, and adopt one with `--take`. If
the model keeps losing or garbling terms of art («cross-entropy method», «off-window»),
`--protect-terms` hands it the multi-word, hyphenated and numbered concepts as fixed
placeholders; on a real abstract it did not help (the model put a locked term in the wrong
place), so try candidates first. Measured on a 1,990-word essay in
Grammarly: its last half scored 3% twice while it carried hand fixes of four or more words
(a few of them the original's own words put back); after redoing those paragraphs with
`--only` and fixing only 1-2 words, 0%. The bibliography was not the cause.

### 7. Rebuild the rhythm

```bash
python3 <skill>/scripts/join.py 01-rewritten.txt -o 02-final.txt --concepts concepts.txt --pauses 2
```

It detects English or Spanish (force it with `--lang en|es`). If it warns about words it
lowercased, check which are proper names; add them to `concepts.txt` and run it again. The
authors of a narrative citation («Zhang et al. (2021) schedule…», «Hu and Chen [13]») and a numbered part of
the paper («Section 2», «Fig. 3», «Tabla 1») keep their capital on their own.
For an abstract or any paragraph over ~150 words, add `--words-per-period 55`: `--pauses 2`
alone gave a 300-word abstract a 150-word sentence (not measured against detectors).
`--pauses 2` leaves two or three periods per paragraph, in blocks of
uneven length, cutting first where a sentence already opens with «Sin embargo», «Por
ejemplo», «Segundo»… and joining the rest with «y» or «;» (always «;» before a sentence
that opens with a subordinate clause or an introductory phrase: «While…», «Aunque…», «In
this paper, …», and a comma before the «and» where the join could be misread: «… with two
baselines, and the rule-based controller charges…»). **Read the joined text once**: a join can
say something neither sentence said. Then you may swap the «y» or «;»
of a join for a logical connector («sin embargo», «por eso», «así», «es decir», «en
cambio») **only where the relation is plain**, one or two words per swap. Measured on a
1,990-word essay: **0% and 0% in Grammarly** with 12 such swaps. Every block keeps at least
two sentences: when a near-copy of the original was left alone between two periods, that
half went up to 6%. Without `--pauses`, every sentence of a paragraph is joined into one
(also measured at 0%, but it reads badly); use it only if the user asks for it.

**In English** `join.py` also leaves out the filler openers "Moreover,", "Furthermore,",
"Additionally,", "In addition,", "Notably," and "Importantly," (they add nothing after
"and"), keeps acronyms like AI or COVID-19 and initials like "John F. Kennedy" intact, and
with `--no-dashes` turns dashes between words (—, –, --) into commas. Use `--no-dashes`
when the user's own writing doesn't use dashes; ask if you don't know. None of this is
measured against detectors yet; it removes what readers notice.

**Don't touch `02-final.txt` afterwards** except for those connector swaps (in Word, with
`fix.py` on `02-final.docx`): any fix goes into `01-rewritten.txt` and you join again.

### 8. Verify and deliver

```bash
python3 <skill>/scripts/check.py 00-original.txt 02-final.txt --concepts concepts.txt
```

For a journal abstract with a word limit, add `--word-limit 250` (the journal's number):
`check.py` prints every version's word count and fails one that is over.

**Every figure must survive.** `check.py` counts each number of the original (years,
amounts, percentages, decimals with their precision, «siglo XX») and exits with 1 if a
version lost one or added one; the run is not done until it prints "FIGURES: all … of the
original are in every version, none added". Put a lost figure back by hand (a one-word
fix); an added one is a detail the original never gave: remove it or regenerate.

Deliver `02-final.txt`, the fidelity table and the list of fixes (`fix.py 01-rewritten.txt
--log`, and the same on `02-final.txt` for the connector swaps: it prints the fixes still in
the text and the words written by hand in all), **in the format the
user will hand in** (headings, bibliography): the context changes ZeroGPT's score. For a
paper, deliver `02-final.tex` and its PDF:

```bash
python3 <skill>/scripts/convert.py 02-final.tex -o 02-final.pdf     # LaTeX: compiles it, BibTeX too
python3 <skill>/scripts/convert.py 02-final.md -o 02-final.pdf      # text from a PDF: a plain PDF
```

It needs a LaTeX engine (TeX Live, MacTeX, MiKTeX or tectonic); without one, it says so and
the `.tex` can be compiled on Overleaf. A Word file is delivered as `02-final.docx`, with its
own layout: `convert.py 02-final.docx -o 02-final.pdf` makes the PDF when LibreOffice is
installed, or the user saves it as PDF from Word. From text it reads the new PDF back and warns if a
figure did not make it in. Warn
that sentences stay longer than in a polished essay. If the text is over ~1,400 words, tell
the user to measure it in Grammarly in two halves; GPTZero's free scan reads 10,000
characters. Ask them to measure in their detector **together with a text of their own
written without AI**, and to tell you what is still flagged.

### 9. Select, for what a detector still flags

ZeroGPT and Grammarly highlight the sentences they flag. For each flagged paragraph:

```bash
python3 <skill>/scripts/rewrite.py 00-original.txt -o 01-rewritten.txt --concepts concepts.txt \
        --only 4 --candidates 6 --temperature 1.1
```

If the paragraph starts with a stock opening, add `--lead` with two other words that fit
the paragraph («Desde la», «La potencia», «Para Aristóteles»; `tells.py` suggests one after a
stock connector). A paragraph over 150 words (or `--max-words`) gets each
candidate built part by part, still one paragraph. Candidates land in
`01-rewritten.txt.candidates/`; tries that lose a
concept, change a quote, invent a reference or copy the original are already discarded.
Each candidate is printed with its tells score, its length («129 words (+4)»: the model
tends to write longer, and an abstract has a word limit) and the review sheet's flags (a
negation added or lost, a claim made firmer, a comparison flipped, a limit on a figure
gone, another result), and the list ends fewest flags, then fewest tells, then shortest, first: read the
flagged ones with most care.
`--max-tells 2` also discards tries above that score (it costs more tries).

1. **Read each candidate against the original** and drop any that loses an idea, even if
   no concept is missing (one dropped a whole sentence about the contradiction between two
   authors). Among the faithful ones, start with the fewest tells.
2. **Have the user measure the survivors joined, inside the whole text**, not alone: a
   paragraph that scores 0% alone can be flagged in context, and the other way round.
3. Adopt the one that passes and join again:

```bash
python3 <skill>/scripts/rewrite.py 00-original.txt -o 01-rewritten.txt --take 4=01-rewritten.txt.candidates/p04-2.txt
python3 <skill>/scripts/join.py 01-rewritten.txt -o 02-final.txt --concepts concepts.txt --pauses 2
```

4. **Any fix to an adopted paragraph gets measured again.** ZeroGPT is deterministic but
   brittle: a one-word fix took a paragraph from 0% to 62%. If a fix breaks it, try the
   next candidate instead of forcing the fix.

## Don't

- **Rewrite it yourself, "humanize" it in your own words, or ask another chat model.**
  That adds the fingerprint this recipe removes. Step 4a edits only the slop, only before
  the base model, and only when the user asks; never after it.
- **Add typos, remove commas or add double spaces.** Not needed: double spaces moved
  nothing (84% → 84%), and joining sentences lowered the score more than any error.
- **Change the paragraphs.** A journal or conference abstract is one paragraph and stays
  one; never split a paragraph to rewrite it (use `--max-words`) or merge two.
- **Feed `rewrite.py` its own output.** A second pass drifts from the meaning (in testing
  it ended at 91%). Candidates are different: each is a fresh first pass from the original.
- **Accept a candidate that changes a quotation or adds a source.** The guard catches the
  usual cases; read for the rest.
- **Turn on the GPU yourself.** `rewrite.py` runs on the CPU unless the user has set
  `HUMANIZE_GPU`; it is their machine's setting.

## Limits (read before promising anything)

1. **It is measured on Grammarly, GPTZero and ZeroGPT**, Spanish essays: Grammarly 0% on three of
   four (10% on an older run); one essay at 0% in all three at once, ZeroGPT only after
   selection (step 9). **English:** ZeroGPT 0% on two essays; **GPTZero in English is not
   passed yet** - its model 4.1o recognizes base-model text (Qwen, Llama and Mistral tested)
   from ~250 words on. If the text is English and the user needs GPTZero, say so **before
   starting**. Never promise a number.
2. **Detectors flag human text too** and change without notice. Hence the human control.
3. **Only English and Spanish** have joining rules and tells. Other languages: the rewrite
   may work, joining and `tells.py` won't.
4. **`tells.py` is a reader's check, not a detector.** A low score does not mean a detector
   passes, and human text can score too (a dash, a list of three). Only strong tells
   justify regenerating on one sighting.
5. **Turnitin and iThenticate cannot be measured from here.** They are sold only to
   institutions and publishers, and since August 2025 Turnitin counts English text from
   "AI bypassers" (humanizers) as AI. The public detectors are a proxy, not a guarantee.

## Responsible use

For text the user or their client signs and answers for: brand content, outreach,
documentation, emails, drafts written with AI help. **Don't use it to pass off graded work
as one's own where AI is banned or must be disclosed.** If that's the destination, flag the
risk before proceeding.

## Files

- `scripts/install_model.py` — downloads and verifies the model (once); `--build-llama`
  builds llama.cpp from source where there is no brew or winget
- `scripts/rewrite.py` — steps 5, 6 and 9: rewrite with the local base model, guard
  fidelity, `--only`, `--candidates`, `--lead`, `--take`
- `scripts/join.py` — step 7: rebuild the rhythm of each paragraph (`--only`)
- `scripts/clean.py` — step 4a: the cleanup work file out, and back in through the gate
- `scripts/review.py` — step 6: each sentence of the original beside the rewrite's, flagged
- `scripts/fix.py` — step 6: a fix of one to three words in one paragraph, in any format;
  `--log` lists the fixes made
- `scripts/check.py` — concepts, negations, figures (counted), their limits, units and currency
  signs, quotations and scope, original against version
- `scripts/latex.py` — LaTeX papers: what is prose, placeholders for math and commands
- `scripts/word.py` — Word files: what is prose, placeholders for formatting and fields
- `scripts/convert.py` — PDF to text, text to PDF, LaTeX to PDF, Word to PDF
- `scripts/blocks.py` — paragraphs and Markdown blocks (code, tables, lists), shared by all
- `scripts/tells.py` — steps 6 and 9: tells of AI writing per paragraph, what to regenerate
- `references/evidence.md` — every measurement
- `references/literature.md` — what twelve papers say about base-model rewriting, detectors and
  fidelity, and what each changed here
- `references/slop-patterns.md` — step 4a: the 26 patterns to edit out, and the rules
- `references/detectors.md` — how to measure in Grammarly, GPTZero, ZeroGPT and Originality.ai, with controls
- `examples/` — worked examples in English and Spanish, and a LaTeX paper with its PDF
