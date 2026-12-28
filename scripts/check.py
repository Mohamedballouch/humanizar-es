#!/usr/bin/env python3
"""Checks that a rewrite keeps the content of the original.

Humanizing changes the surface (rhythm, syntax, vocabulary). The content -names,
figures, technical terms, negations- has to survive intact. This script checks it
in two ways:

  1. Concepts: every concept of the original must appear in every variant.
     Concepts come from a file (--concepts) or, if none is given, are extracted
     automatically from the original (proper nouns, figures, terms in
     parentheses or quotes).
  2. Negations: warns if a negative construction of the original ("no
     contradiction", "never", "without") disappears from the variant. It is the
     most dangerous error: it flips the meaning and no proofreader catches it.
  3. Figures: every number of the original (a year, an amount, a percentage, a decimal
     with its precision, a roman numeral like «siglo XX») must be in the variant as many
     times, and the variant must not add one. Both are errors: «60%» -> «sixty percent»,
     a dropped year, a «0.50» that became «0.5», an invented «35%».

Standard library only.

Usage:
  check.py original.txt variant.txt [variant2.txt ...]
  check.py original.txt variant.txt --concepts concepts.txt
  check.py original.txt --list     # show which concepts it extracts

Concepts file format (one per line, # for comments):
  Aristotle | the Stagirite       <- variants separated by |; any one is enough
  principle of non-contradiction
  antinomy                        <- whole word; accepts the plural (antinomies, policy ->
                                     policies, luz -> luces)
  subatomic*                      <- with * it matches by prefix: subatomic, subatomics...
  C#                              <- a # starts a comment only at the start or after a space
Matching ignores case and accents.

Exit code: 0 if every variant keeps 100% of the concepts and every figure, 1 if any
loses a concept or loses or adds a figure, 2 on a usage error.
"""
import argparse
import collections
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blocks  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):  # so a Windows console does not choke on «» or ñ
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

# Spanish and English
NEGATIONS = (r"no|ni|nunca|jamas|tampoco|sin|nadie|nada|ningun|ninguna|ninguno|"
             r"not|never|nor|without|none|nobody|nothing|neither|cannot")

# How strongly a paper states a claim. A rewrite that drops «may» or «suggests», or adds
# «significant» or «demonstrates», changes what the authors claim even when every figure and
# term survives: a real run turned «neither superiority nor equivalence is established» into
# «no significant difference», and a cleanup turned «addressing» into «solved». A real try
# turned «this strategy is expected to reduce production costs» into «… which will reduce».
HEDGES = re.compile(r"(?<!\w)(?:may|might|could|possibl[ey]|perhaps|maybe|likely|probabl[ey]|potentially|"
                    r"expect(?:s|ed)?\s+to|anticipated\s+to|se\s+espera|se\s+preve|previsiblemente|"
                    # before a figure: «roughly 37%» -> «about 37%» is the same claim, «37%» a firmer one
                    r"(?:about|around|nearly|almost|circa|close\s+to|some|cerca\s+del?|"
                    r"alrededor\s+del?|casi|unos|unas)(?=\s+[$€£¥]?\d)|estimat(?:e|es|ed)|"
                    r"suggest(?:s|ed|ing)?|indicat(?:e|es|ed|ing)|impl(?:y|ies|ied|ying)|"
                    r"appears?|appeared|seems?|seemed|"
                    r"tends?|tended|partly|partially|approximately|roughly|preliminary|"
                    r"puede[n]?|podria[n]?|posiblemente|probablemente|quiza[s]?|sugiere[n]?|"
                    r"indica[n]?|parece[n]?|tiende[n]?|aproximadamente|parcialmente)(?!\w)")
BOOSTERS = re.compile(r"(?<!\w)(?:clearly|prov(?:e|es|ed|en|ing)|demonstrat(?:e|es|ed|ing)|"
                      r"confirm(?:s|ed|ing)?|conclusive(?:ly)?|definitely|certainly|undoubtedly|"
                      r"significant(?:ly)?|strongly|always|"
                      r"claramente|demuestra[n]?|prueba[n]?|confirma[n]?|significativ[oa]s?|"
                      r"significativamente|sin duda|siempre)(?!\w)")


COMPARE = r"(?:out-?perform|beat|surpass|exceed|outstrip|outdo|overtak|outpac|outrank|dominat)\w*"
COMPARE_ACTIVE = re.compile(r"(?<!\w)" + COMPARE)
COMPARE_PASSIVE = re.compile(r"(?<!\w)(?:is|are|was|were|be|been|being|gets?|got)\s+(?:\w+\s+){0,2}?"
                             + COMPARE + r"\s+(?:[\w,-]+\s+){0,5}?by(?!\w)")
OPPOSITES = (("superior", "inferior"), ("better", "worse"), ("outperform", "underperform"),
             ("mejor", "peor"))  # word beginnings: «outperforms», «worsened»


# «DDQN was lower than MILP» and «MILP was higher than DDQN» say one thing; each row is a
# scale of its own, so that «a lower cost» is not set against «a better result».
SCALES = ((r"lower|smaller|less|fewer|menor(?:es)?|menos|inferior(?:es)?",
           r"higher|larger|greater|more|mayor(?:es)?|mas|superior(?:es)?"),
          (r"worse|peor(?:es)?", r"better|mejor(?:es)?"),
          (r"slower|mas\s+lent[oa]s?", r"faster|quicker|mas\s+rapid[oa]s?"),
          (r"cheaper|mas\s+barat[oa]s?", r"(?:more\s+)?expensive|costlier|mas\s+car[oa]s?"))
_THAN = r"(?!\w)[^.;:]{0,40}?(?<!\w)(?:than|que|al?|del?)(?!\w)"
_AGAINST = re.compile(r"(?:compared\s+(?:with|to)|relative\s+to|against|versus|vs\.?|unlike|frente\s+al?|"
                      r"comparad[oa]s?\s+con|respecto\s+al?)\s+(?:the\s+|el\s+|la\s+|los\s+|las\s+)?$")


def compared(text, names):
    """{(name, name, scale): {«less», «more»}}: how each pair of names is compared, always
    told from the first in the alphabet."""
    out = {}
    for sentence in _SENTENCES.split(text):
        for part in re.split(r"[;:]\s|,?\s(?:whereas|while|mientras)\s", norm(sentence)):
            at = sorted((m.start(), n) for n in names for m in pattern(n).finditer(part))
            for row, (less, more) in enumerate(SCALES):
                for m in re.finditer(rf"(?<!\w)(?:(?P<less>{less})|(?P<more>{more}))(?!\w)", part):
                    before = [(i, n) for i, n in at if i < m.start()]
                    after = [n for i, n in at if i > m.start()]
                    ref = [n for i, n in before if _AGAINST.search(part[:i])]
                    if ref:  # «compared with MILP, DDQN had a lower cost»
                        who = [n for _, n in before if n != ref[-1]] or after
                        pair = (who[0], ref[-1]) if who else None
                    elif before and after and re.match(_THAN, part[m.end():]):
                        pair = (before[-1][1], after[0])
                    else:
                        pair = None
                    if not pair or pair[0] == pair[1]:
                        continue
                    side = m.lastgroup if pair[0] < pair[1] else {"less": "more", "more": "less"}[m.lastgroup]
                    out.setdefault((*sorted(pair), row), set()).add(side)
    return out


def comparison_changes(original, variant, terms=()):
    """What may have flipped a comparison: an active «outperform» that came back passive
    («controllers are out-performed by rule based scheduling», in a real try that passed
    every other check) or the other way round, and «superior» that became «inferior». The
    new words can be right; who beats whom is what to read."""
    o, v = norm(original), norm(variant)
    out = []
    po, pv = len(COMPARE_PASSIVE.findall(o)), len(COMPARE_PASSIVE.findall(v))
    ao, av = len(COMPARE_ACTIVE.findall(o)) - po, len(COMPARE_ACTIVE.findall(v)) - pv
    if pv > po and ao > 0:
        out.append("active «%s» came back passive («… by»)" % COMPARE_ACTIVE.search(o).group(0))
    elif pv < po and av > ao:
        out.append("passive «… by» came back active")
    names = {norm(t) for t in terms if t} | {norm(a) for a in re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", original)}
    a, b = compared(original, names), compared(variant, names)
    for x, y, row in a:
        if len(a[x, y, row]) == len(b.get((x, y, row), ())) == 1 and a[x, y, row] != b[x, y, row]:
            show = lambda n: next((w for w in re.findall(r"[\w-]+", original) if norm(w) == n), n)  # noqa: E731
            out.append(f"«{show(x)}» and «{show(y)}» are compared the other way round")
    has = lambda stem, t: re.search(r"(?<!\w)" + stem, t) is not None  # noqa: E731
    for a, b in OPPOSITES:
        for x, y in ((a, b), (b, a)):
            if has(x, o) and not has(y, o) and has(y, v):
                out.append(f"«{x}» became «{y}»")
    return out


APPROXIMATELY = re.compile(r"about|around|nearly|almost|circa|close\s+to|some|estimat(?:e|es|ed)|roughly|"
                           r"approximately|cerca\s+del?|alrededor\s+del?|casi|unos|unas|aproximadamente")


def claim_changes(original, variant):
    """(hedges dropped, boosters added), as written, when the variant has fewer hedges or
    more boosters in all than the original: «may» -> «might» is the same claim, «may» -> «»
    a firmer one. The words for «approximately» count as one: «roughly 37%» -> «about 37%»
    drops nothing."""
    def count(rx, t):
        found, spelled = collections.Counter(), {}
        for m in rx.finditer(norm(t)):
            key = "≈" if APPROXIMATELY.fullmatch(m.group(0)) else m.group(0)
            found[key] += 1
            spelled.setdefault(key, m.group(0))
        return found, spelled
    (ho, so), (hv, _) = count(HEDGES, original), count(HEDGES, variant)
    (bo, _), (bv, sv) = count(BOOSTERS, original), count(BOOSTERS, variant)
    hedges = sorted(so[k] for k in (ho - hv).elements()) if sum(ho.values()) > sum(hv.values()) else []
    boosters = sorted(sv[k] for k in (bv - bo).elements()) if sum(bv.values()) > sum(bo.values()) else []
    return hedges, boosters


# How much of something a sentence speaks of, whether counted («some plants») or in time
# («sometimes»): «some machines» -> «all machines» is another finding with no hedge lost. Judges
# that compare whole paragraphs let such a change pass more often once the text around it is
# reworded (Kaliutau 2026, arXiv:2611.37726), and a rewrite rewords all of it. The first that
# matches wins: «a few» is «some», and so is «not all». «Almost all» is more than «most»: the
# model wrote «in almost all the weeks» for «in most of the simulated weeks».
AMOUNTS = (
    ("nearly all", r"(?:almost|nearly|practically|virtually)\s+(?:all|every\w*|always)|casi\s+(?:tod[oa]s?|siempre)"),
    ("most", r"(?<!at\s)(?<!the\s)most(?!\s+(?:\w+ly\s+)?(?:"
             r"accurate|efficient|common|important|effective|likely|recent|relevant|suitable|\w+(?:ive|ant|ent|al|ed|ble|ous|ful|ing))"
             r"(?!\w))|mostly|majority|usually|generally|"
             r"mayoria|mayor\s+parte|normalmente|generalmente|por\s+lo\s+general|"
             r"suel(?:e|en|ia|ian)"),
    ("some", r"not\s+(?:all|every\w*|always)|(?:a|the|last|past|next|first|these|those)\s+few|some(?=\s+(?!\d))|several|sometimes|occasionally|certain(?=\s+\w+s\b)|"
             r"no\s+(?:tod[oa]s|siempre)|algun[oa]s|vari[oa]s|unos\s+pocos|unas\s+pocas|a\s+veces|"
             r"en\s+ocasiones|ciert[oa]s"),
    ("few", r"(?:very\s+|only\s+a\s+)?few(?!er)|rarely|seldom|hardly\s+ever|scarcely|infrequently|"
            r"poc[oa]s|rara\s+vez|raramente|casi\s+nunca"),
    ("many", r"many|often|frequently|regularly|a\s+(?:large|great|high)\s+(?:number|proportion|share)|numerous|much\s+of|"
             r"much[oa]s|a\s+menudo|con\s+frecuencia|frecuentemente|gran\s+(?:parte|numero|cantidad)|numeros[oa]s"),
    ("all", r"(?<!at\s)(?<!after\s)(?<!above\s)all(?!\s+(?:but|of\s+(?:which|whom|this|these|them)|the\s+(?:same|more))(?!\w))|every(?!\s+\d)\w*|always|entire(?:ly)?|"
            r"(?<!sobre\s)(?<!ante\s)(?<!del\s)tod[oa]s?(?!\s+(?:menos|ello))|siempre(?!\s+(?:que|y\s+cuando))|cada(?!\s+(?:\d|vez))"),
)
_AMOUNT = re.compile(r"(?<!\w)(?:" + "|".join(f"(?P<{k.split()[0]}>{rx})" for k, rx in AMOUNTS) + r")(?!\w)")
# «often» for «usually» or «most» for «many» is a nuance; these are not
_FAR = {frozenset(p) for p in (("all", "most"), ("all", "many"), ("all", "some"), ("all", "few"), ("most", "few"),
                               ("most", "some"), ("many", "few"), ("some", "few"), ("nearly", "all"),
                               ("nearly", "most"), ("nearly", "many"), ("nearly", "some"), ("nearly", "few"))}
# What one must, should or can do.
DUTIES = (("must", r"must|ha(?:s|ve|d)\s+to|needs?\s+to|required\s+to|shall|obliged\s+to|deb(?:e|en|ia|ian)(?!\s+de\b)|"
                   r"tienen?\s+que|hay\s+que|es\s+(?:necesario|obligatorio)"),
          ("should", r"should|ought\s+to|recommended|advisable|deberia[n]?|convien?e|conviene|recomendable"),
          ("can", r"can|could|may|might|able\s+to|allowed\s+to|puede[n]?|podria[n]?"))
# «must not» and «may not» both forbid; negation_changes sees to «not»
_DUTY = re.compile(r"(?<!\w)(?<!no\s)(?:" + "|".join(f"(?P<{k}>{rx})" for k, rx in DUTIES) + r")(?!\w|\s+(?:not|never)\b)")
# Two things that go together, and one that makes the other: 81% of the news stories overstated
# a causal claim when the press release did (Sumner et al. 2014, doi:10.1136/bmj.g7015).
_TOGETHER = re.compile(r"(?<!\w)(?:associat(?:ed|ion|ions)|correlat\w+|linked|related|relationship|coincid\w+|"
                       r"asoci(?:a|an|ad[oa]s?|acion|aciones)|correlacion\w*|relacion(?:ad[oa]s?|a|an)?|vinculad[oa]s?|"
                       r"coincid\w+)(?!\w)")
_CAUSE = re.compile(r"(?<!\w)(?:caus(?:e|es|ed|ing)|(?:leads?|leading|led)\s+to|results?\s+in|resulted\s+in|resulting\s+in|"
                    r"due\s+to|because\s+of|drives?|drove|driven\s+by|triggers?|triggered|"
                    r"causa[n]?|causaron|causo|provoca[n]?|provoco|conduce[n]?\s+a|debid[oa]s?\s+a|a\s+causa\s+de|"
                    r"genera[n]?)(?!\w)")
# What works against something, and what brings it about. In a real try, battery degradation that
# «could offset part of the savings» came back as one that «may lead to partial savings»: every
# word of the concepts file there, and an NLI model saw no contradiction either.
_WORKS_AGAINST = re.compile(r"(?<!\w)(?:offset(?:s|ting)?|outweigh\w*|cancel\w*|erod\w+|undermin\w+|hinder\w*|hamper\w*|"
                            r"prevent\w*|imped\w+|counteract\w*|compromis\w+|jeopardi\w+|"
                            r"contrarrest\w+|compensar?|compensan|anula[n]?|impid\w+|impedir\w*|obstaculi\w+|dificult\w+)(?!\w)")
_BRINGS = re.compile(r"(?<!\w)(?:(?:leads?|leading|led)\s+to|results?\s+in|resulted\s+in|contribut\w+|enabl\w+|ensur\w+|"
                     r"provid(?:e|es|ed|ing)|generat(?:e|es|ed|ing)|produc(?:e|es|ed|ing)|bring(?:s|ing)?|allow\w*|"
                     r"conduc\w+\s+a|contribuy\w+|permit\w+|garanti\w+|proporciona\w*|aporta\w*|produc(?:e|en|ir))(?!\w)")
# What was measured. Two runs of two wrote «higher energy usage» and «increased energy
# consumption» for «higher energy costs».
MEASURES = (("cost", r"costs?|bills?|expens(?:e|es)|expenditures?|costes?|costos?|facturas?|gastos?"),
            ("price", r"prices?|precios?"), ("consumption", r"consumption|usage|consumos?"),
            ("power", r"power(?!\s+(?:plant|grid|system|network)s?)|potencias?"), ("accuracy", r"accurac(?:y|ies)|exactitud"),
            ("precision", r"precision"), ("recall", r"recall|sensitivity|sensibilidad"), ("risk", r"risks?|riesgos?"),
            ("mortality", r"mortality|deaths?|mortalidad|muertes?"), ("incidence", r"incidence|incidencia"),
            ("prevalence", r"prevalence|prevalencia"))
_MEASURE = re.compile(r"(?<!\w)(?:" + "|".join(f"(?P<{k}>{rx})" for k, rx in MEASURES) + r")(?!\w)")
# Praise and priority the authors did not claim: «potent» -> «unprecedented», «a controller» ->
# «the first controller» (the «unsupported» class of Zhang 2026, arXiv:2607.16212).
_CLAIMED = re.compile(r"(?<!\w)(?:unprecedented|groundbreaking|revolutionary|unparalleled|remarkabl[ey]|unique|"
                      r"state-of-the-art|never\s+before|dramatic(?:ally)?|drastic(?:ally)?|crucial(?:ly)?|"
                      r"for\s+the\s+first\s+time|(?:the|our)\s+first(?=\s+[^\W\d]+)(?!\s+(?:is|was|one|of)\b)|"
                      r"sin\s+precedentes|revolucionari[oa]s?|notablemente|unic[oa]s?|drasticamente|crucial(?:es)?|"
                      r"por\s+primera\s+vez|(?:el|la)\s+primer[oa]?(?=\s+[^\W\d]+))(?!\w)")
_ONE_OF = re.compile(r"(?<!\w)(?:(?:one|some)\s+of|among)\s+the\s+(first|best|most|main|\w{3,}est)(?!\w)|"
                     r"(?<!\w)(?:un[oa]s?\s+de|entre)\s+l[oa]s\s+(primer|mejor|mayor|principal|mas(?=\s))")
_ORDINAL = re.compile(r"(?<!\w)(?:first\w*|initial\w*|primer\w*|inicial\w*|novel|new|nuev[oa]s?|only|sol[oa]|solamente)(?!\w)")


def scope_changes(original, variant):
    """What makes a sentence say more, or less, than the authors did without touching a figure
    or a hedge: «some» for «all», «should» for «must», «causes» for «is associated with»,
    «leads to» for «offsets», «consumption» for «cost», a «first» or an «unprecedented» nobody
    claimed. An amount, a duty or a measure counts only when one came for another; many good
    rewrites drop or add a word of these."""
    o, v = norm(original), norm(variant)
    out = []

    def swapped(rx, far):
        a, b = ([(m.lastgroup, m.group(0)) for m in rx.finditer(t)] for t in (o, v))
        ca, cb = collections.Counter(k for k, _ in a), collections.Counter(k for k, _ in b)
        gone, new = list((ca - cb).elements()), list((cb - ca).elements())
        for x in gone:
            y = next((y for y in new if far(x, y)), None)
            if y is not None:
                new.remove(y)
                out.append("«%s» became «%s»" % (next(w for k, w in a if k == x), next(w for k, w in b if k == y)))
    swapped(_AMOUNT, lambda x, y: frozenset((x, y)) in _FAR)
    swapped(_DUTY, lambda x, y: "must" in (x, y))
    ma, mb = ({m.lastgroup: m.group(0) for m in _MEASURE.finditer(t)} for t in (o, v))
    gone, new = [ma[k] for k in ma if k not in mb], [mb[k] for k in mb if k not in ma]
    out += [f"«{x}» became «{y}»" for x, y in zip(gone, new)]
    ta, tb, ca, cb = (rx.findall(t) for rx in (_TOGETHER, _CAUSE) for t in (o, v))
    if len(ta) > len(tb) and len(cb) > len(ca):
        out.append(f"«{ta[0]}» became «{cb[-1]}»")
    if len(_WORKS_AGAINST.findall(o)) > len(_WORKS_AGAINST.findall(v)) and len(_BRINGS.findall(v)) > len(_BRINGS.findall(o)):
        out.append(f"«{_WORKS_AGAINST.search(o).group(0)}» became «{_BRINGS.findall(v)[-1]}»")
    for m in _ONE_OF.finditer(o):  # «one of the first studies» -> «the first study»
        word = m.group(1) or m.group(2)
        if not _ONE_OF.search(v) and re.search(rf"(?<!\w)(?:the|el|la)\s+(?:\w+\s+)?{word}", v):
            out.append(f"«{m.group(0)}» became «{word}»")
    if len(_CLAIMED.findall(v)) > len(_CLAIMED.findall(o)):
        have, numbered = _CLAIMED.findall(o), _ORDINAL.search(o)  # «First, we…» -> «The first step…»
        new = [x for x in _CLAIMED.findall(v) if x not in have and not (numbered and re.search("first|primer", x))]
        out += [f"«{x}» is new" for x in new[:1]]
    return out


QUOTE = re.compile(r'"([^"\n]{0,800})"|“([^”\n]{0,800})”|«([^»\n]{0,800})»')


def quotations(text):
    """Quoted passages of 12+ characters, paired in order: in «called it "naive" while
    others said "bold"» there are two short quotes, not one long one between them."""
    return [q for m in QUOTE.finditer(text) for q in [next(g for g in m.groups() if g is not None)] if len(q) >= 12]


def quote_changes(original, variant):
    """Quotations of the original that are not word for word in the variant, or are there
    without quotation marks: another author's words as one's own. The quoted words are what
    humanizers change most: 11 to 15 of 15 in every one of 11 commercial tools (Wang et al.
    2026, arXiv:2611.00359)."""
    flat = lambda s: " ".join(s.replace("’", "'").replace("‘", "'").lower().split()).strip(" .,;:")  # noqa: E731
    have, out = flat(variant), []
    # any mark will do, and a quotation may now sit inside a longer one
    marked = [flat(q) for q in re.findall(r"[\"“”«‘'’]([^\"“”«»\n]{8,800}?)[\"“”»’'](?!\w)", variant)] + [
        flat(q) for q in quotations(variant)]
    for q in quotations(original):
        short = " ".join(q.split()[:6]) + ("…" if len(q.split()) > 6 else "")
        if flat(q) not in have:
            out.append(f"«{short}» is not word for word")
        elif not any(flat(q) in m for m in marked):
            out.append(f"«{short}» lost its quotation marks")
    return out


# Capitalized words that are not proper nouns even when they do not open a sentence.
NOT_PROPER = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "y", "o", "en",
    "a", "al", "por", "para", "con", "sin", "que", "se", "su", "sus", "lo", "es",
    "este", "esta", "estos", "estas", "ese", "esa", "como", "pero", "si", "no",
    "the", "an", "of", "and", "or", "in", "on", "at", "for", "to", "with", "by", "from",
    "this", "that", "these", "those", "it", "its", "but", "if", "when", "while", "as",
}


APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "‐": "-", "‑": "-"})


def norm(s):
    """Lowercase and without accents, curly apostrophes straight, to compare regardless of
    spelling."""
    s = unicodedata.normalize("NFD", s.lower().translate(APOSTROPHES))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# British and American spellings of the same word match each other in a concept:
# «realised» finds «realized», «optimiser's» finds «optimizer's», «modelling» «modeling».
FLEX = ((re.compile(r"(?<=\w)i[sz](?=(?:e|es|ed|er|ers|ing|ation|ations|able)$)"), "i[sz]"),
        (re.compile(r"(?<=\w)y[sz](?=(?:e|es|ed|er|ers|ing)$)"), "y[sz]"),
        (re.compile(r"(?<=[aeiou])ll(?=(?:ing|ed|er|ers)$)"), "ll?"))


def _word(w):
    """One word of a concept as a regex: hyphens match a hyphen, a space or nothing
    («on-site» = «on site» = «onsite»), and British and American spellings match."""
    out = []
    for piece in w.split("-"):
        stem = re.sub(r"'s$", "", piece)
        rx = re.escape(stem)
        for pat, repl in FLEX:
            m = pat.search(stem)
            if m:
                rx = re.escape(stem[:m.start()]) + repl + re.escape(stem[m.end():])
                break
        out.append(rx + (re.escape(piece[len(stem):]) if stem != piece else ""))
    return r"[\s-]?".join(out)


def pattern(term):
    """Whole word (optional plural), flexible spaces. With a trailing *, matches
    by prefix. So "ser" does not match "servicio". A term of two plain words also matches
    the orders English moves it into: «outage cost*» finds «the cost of outages», and
    «on-site microgrid» «microgrids on-site» (a real run lost 3 of 10 tries to those). In a
    longer term every word may be plural, and Spanish may add its «de»: «red neuronal» finds
    «redes neuronales», and «generadores diésel» «generadores de diésel» (another try)."""
    raw = term.strip()
    term = norm(term).strip()
    prefix = term.endswith("*")
    parts = [_word(p) for p in term.rstrip("*").split()]
    if not prefix and re.search(r"[^aeiou]y$", parts[-1]):
        parts[-1] = parts[-1][:-1] + "(?:y|ie)"  # policy, policies
    elif not prefix and parts[-1].endswith("z"):
        parts[-1] = parts[-1][:-1] + "(?:z|c(?=es))"  # luz, luces
    end = "" if prefix else r"(?:e?s)?(?!\w)"
    inner = [x + ("(?:e?s)?" if len(x) >= 3 and not x.endswith("s") else "") for x in parts[:-1]]
    body = "".join(x + r"[\s-]+(?:de\s+)?" for x in inner) + parts[-1] + end
    words = raw.rstrip("*").split()
    if len(words) == 2 and raw == raw.lower() and all(re.fullmatch(r"[a-z][a-z-]*", w) for w in words):
        a, b = parts
        moved = [b + (r"\w*" if prefix else r"(?:e?s)?") + r"\s+of\s+(?:the\s+|an?\s+)?" + a + r"(?:e?s)?(?!\w)"]
        if "-" in words[0]:  # an adjective that also goes after the noun
            moved.append(b + (r"\w*" if prefix else r"(?:e?s)?") + r"\s+" + a + r"(?!\w)")
        body = "(?:" + "|".join([body] + moved) + ")"
    return re.compile(r"(?<!\w)" + body)


def load_concepts(path):
    concepts = []
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            line = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip()
            if not line:
                continue
            variants = [v.strip() for v in line.split("|") if v.strip()]
            concepts.append((variants[0], variants))
    return concepts


# Numbered parts of a paper: «Section 2», «Fig. 3», «Tabla 1». They are not names to guard
# (the automatic list of two papers carried «Section», «Sección» and «Fig»), and they keep
# their capital when a sentence that opens with one is joined (join.py).
PART_LABELS = (r"Sections?|Secs?\.|Figures?|Figs?\.|Tables?|Equations?|Eqs?\.|Chapters?|Appendix|"
               r"Appendices|Algorithms?|Theorems?|Lemmas?|Propositions?|Corollary|Definitions?|"
               r"Listings?|Secci[oó]n|Secciones|Figuras?|Tablas?|Ecuaci[oó]n|Ecuaciones|"
               r"Cap[ií]tulos?|Ap[eé]ndices?|Anexos?|Algoritmos?|Teoremas?|Lemas?")

# Hyphenated words too common to be terms of a text.
HYPHEN_COMMON = {"well-known", "so-called", "long-term", "short-term", "up-to-date", "e-mail",
                 "follow-up", "built-in", "one-to-one"}


def extract_concepts(text):
    """Extracts candidates for untouchable content. It is a heuristic: review the
    list with --list and, for serious work, pass a file with --concepts."""
    found = {}
    defined = {norm(long_form) for long_form, _ in definitions(text)}

    def add(t, alternatives=()):
        t = t.strip(" .,;:«»\"'()")
        words = t.split()
        while len(words) > 1 and norm(words[0]) in NOT_PROPER:
            words = words[1:]  # "el noumeno" -> "noumeno"
        t = " ".join(words)
        if len(t) >= 3 and norm(t) not in found:
            found[norm(t)] = [t, *alternatives]

    # 1. proper nouns: capitalized words and their inner joins ("Tomas de Aquino").
    #    The word that opens a sentence is dropped because its capital may be only
    #    positional: a name that ONLY appears at the start of a sentence is not
    #    detected. That is why the automatic list is just a starting point.
    #    A capital joins its hyphenated parts: «Q-Learning», «COVID-19», «GPT-4».
    capital = r"[A-ZÁÉÍÓÚÑÜ](?:[\wáéíóúñü]+(?:-[\wáéíóúñü]+)*|(?:-[\wáéíóúñü]+)+)"
    joiner = r"(?:\s+(?:de|del|la|las|los|y|of|the)\s+|\s+)"
    for m in re.finditer(rf"{capital}(?:{joiner}{capital})*", text):
        start = m.start()
        before = text[:start].rstrip()
        # a paragraph's first word opens a sentence too, whatever ends the block before it
        # (a heading has no full stop: «Manufacturing accounts for…» was listed as a name)
        opens_sentence = (not before or before[-1] in ".!?¿¡:«\"—"
                          or "\n\n" in text[len(before):start])
        words = m.group(0).split()
        if opens_sentence:
            words = words[1:]  # the first one is capitalized by position
            while words and norm(words[0]) in NOT_PROPER:
                words = words[1:]
        if len(words) == 1 and (re.fullmatch(PART_LABELS, words[0])
                                or re.fullmatch(PART_LABELS, words[0] + ".")):
            continue  # «Section 2 reviews…»
        if words and norm(words[0]) not in NOT_PROPER:
            # "Immanuel Kant" also counts as "Kant" in the variant; a term of art does not:
            # «Deep Q-Learning» is not «Q-Learning», nor «Markov Decision Process (MDP)»
            # «Process».
            name = " ".join(words)
            alt = ([words[-1]] if 1 < len(words) <= 3 and words[-1][0].isupper()
                   and "-" not in name and norm(name) not in defined else [])
            add(name, alt)

    # 1b. hyphenated terms («decision-making», «non-emergency», «on-site»)
    for m in re.finditer(r"(?<![\w-])[a-záéíóúñü]+(?:-[a-záéíóúñü]+)+(?![\w-])", text):
        if norm(m.group(0)) not in HYPHEN_COMMON:
            add(m.group(0))

    # 2. figures, percentages and dates
    for m in re.finditer(r"(?:" + SPACED + r"|\d+(?:[.,]\d+)*)\s*%?", text):
        add(m.group(0))

    # 3. short terms in parentheses or angle quotes (not a formula: it is kept as a piece)
    for m in re.finditer(r"\(([^()]{2,40})\)|«([^«»]{2,40})»", text):
        term = m.group(1) or m.group(2)  # nor a cross-reference, «(see Table 2)»
        if not re.search(r"[\\^_{}=$]", term) and not re.match(r"(?:see|cf\.?|v[eé]ase|ver)\s", term, re.I):
            add(term)

    return [(v[0], v) for v in found.values()]


# Phrases with a negation word that negate nothing: «not only X but also Y» adds, «X, if
# not Y» says «X or even Y», «whether or not» covers both. A real run turned «maintaining,
# if not improving,» into «maintain or improve» and the review flagged a lost «not
# improving»; and a rewrite that drops «not only… but also», a stock tell, was flagged too.
# A conditional «if not» («if not treated, …») has no comma before it and still counts.
# «sin embargo» and «no obstante» are connectors: the Spanish example's own rewrite was
# reported as adding the negation «sin embargo».
NOT_NEGATING = re.compile(r"(?<!\w)(?:not\s+(?:only|just|merely|simply|least)|whether\s+or\s+not"
                          r"|no\s+(?:solo|solamente|unicamente|obstante)|sin\s+embargo)(?!\w)"
                          r"|,\s*if\s+not(?=\s+\w)")


# «non- emergency»: a hyphen and a space inside a word, as a line break in a PDF leaves it
# (a real abstract was pasted that way). Not a suspended hyphen: «short- and long-term».
BROKEN_HYPHEN = re.compile(r"(?<![\w-])\w+- (?!(?:and|or|nor|to|y|e|o|u|ni)\b)[a-záéíóúñü]\w*")


def broken_hyphens(text):
    """The words of the text split by a hyphen and a space («non- emergency»)."""
    return list(dict.fromkeys(m.group(0) for m in BROKEN_HYPHEN.finditer(text)))


def prose_to_rewrite(text, fmt="text"):
    """The prose rewrite.py will rewrite, a paragraph or list item per block: no headings,
    titles, tables, code, quotations or references section. Those are copied byte for byte,
    so a name that only appears there is not a concept a rewrite can lose: the automatic
    list of a paper carried «Paris», «Total» and «Controller» from its bibliography and a
    table."""
    out = []
    for p in blocks.parse(text, fmt)[1]:
        texts = blocks.units(p, fmt)
        if texts and not blocks.is_title(texts[0] if fmt == "docx" else p):
            out += [" ".join(t.split()) for t in texts]
    return "\n\n".join(out)


def negations(text):
    """Normalized 'negation + next word' pairs of the text, with how often each appears:
    a negation lost in one sentence is not hidden by the same pair in another. Quotes and
    parentheses are ignored ('no «contradiccion»' counts as 'no contradiccion'), and
    English contractions count as 'not' ("doesn't apply" = "does not apply"). Phrases
    that negate nothing (NOT_NEGATING) are left out."""
    clean = re.sub(r"n['’]t(?!\w)", " not", norm(text))
    clean = re.sub(r"[«»\"“”‘’()\[\]]", " ", clean)
    clean = NOT_NEGATING.sub(" ", clean)
    return collections.Counter(
        f"{a} {b}"
        for a, b in re.findall(rf"(?<!\w)({NEGATIONS})\s+(\w+)", clean)
    )


# Word beginnings that pull in opposite directions: after the same negation, one for the
# other is an inversion («does not increase» -> «does not decrease»), not a synonym.
DIRECTIONS = (("increas", "decreas"), ("increas", "reduc"), ("rais", "lower"), ("ris", "fall"),
              ("grow", "shrink"), ("more", "less"), ("higher", "lower"), ("improv", "worsen"),
              ("improv", "degrad"), ("above", "below"), ("gain", "los"), ("better", "worse"),
              ("aument", "disminu"), ("aument", "reduc"), ("sub", "baj"), ("mayor", "menor"),
              ("mas", "menos"), ("mejor", "empeor"), ("mejor", "peor"))


def _negation_contexts(text):
    """[(«negation word», the pair, the word beginnings that follow it in its sentence)]."""
    clean = re.sub(r"n['’]t(?!\w)", " not", norm(text))
    clean = re.sub(r"[«»\"“”‘’()\[\]]", " ", clean)
    clean = NOT_NEGATING.sub(" ", clean)
    out = []
    for m in re.finditer(rf"(?<!\w)({NEGATIONS})\s+(\w+)", clean):
        rest = re.split(r"[.!?;:]", clean[m.end():m.end() + 120])[0]
        out.append((m.group(1), f"{m.group(1)} {m.group(2)}",
                    {w[:5] for w in re.findall(r"[^\W\d]{4,}", rest)[:5]}))
    return out


def negation_changes(original, variant):
    """(added, lost): the 'negation + next word' pairs the variant has more and fewer times
    than the original. A negation that stayed where it was with another word after it is
    neither: «cannot react to stochastic machine failures» -> «cannot respond to the
    stochastic nature of machine failures», «without lowering throughput» -> «without
    reducing throughput» (three of the five negation flags of a real paper run). It is the
    same negation when the same negation word is followed, in its sentence, by a word the
    other also has; not when the two next words pull in opposite directions («not
    increase» -> «not decrease»)."""
    no, nv = negations(original), negations(variant)
    added, lost = nv - no, no - nv
    if added and lost:
        was = [c for c in _negation_contexts(original) if lost[c[1]]]
        for neg, pair, after in _negation_contexts(variant):
            if not added[pair]:
                continue
            y = pair.split()[1]
            same = [(len(after & after_o), -k) for k, (neg_o, pair_o, after_o) in enumerate(was)
                    if neg == neg_o and after & after_o and lost[pair_o] and not any(
                        (x.startswith(a) and y.startswith(b)) or (x.startswith(b) and y.startswith(a))
                        for x in [pair_o.split()[1]] for a, b in DIRECTIONS)]
            if same:  # the one that shares most of what follows
                k = -max(same)[1]
                added[pair] -= 1
                lost[was[k][1]] -= 1
                del was[k]
    return sorted((+added).elements()), sorted((+lost).elements())


def side_by_side(a, b):
    """The paragraphs of two versions in pairs, or the two whole texts when their number
    differs: what one paragraph gained does not hide what another lost."""
    pa = [x for x in re.split(r"\n[ \t]*\n", a.strip()) if x.strip()]
    pb = [x for x in re.split(r"\n[ \t]*\n", b.strip()) if x.strip()]
    return list(zip(pa, pb)) if len(pa) == len(pb) else [(a, b)]


# Figures: numbers in digits, and roman numerals of two or more letters made of I, V and
# X («siglo XX», «Phase II», «World War II»). ML, CV or DL are not numerals here.
# A minus sign is part of the figure («-0.7» and «0.7» are opposite results) when it stands
# where a sign can: after a space, «(», «[», «=», «$» or at the start, never inside «5-7»
# or «COVID-19». A «+» is not: «+2.8» is 2.8.
# «150 000» (and «1 234 567,8»), thousands in groups of three after a space, as Spanish and
# the SI write them, is one figure: read as «150» and «000», a rewrite that wrote «150.000»
# had lost two figures and added one.
SPACED = r"(?<![\d.,])[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+(?!\d)(?:[.,]\d+)?"
NUMBER = re.compile(r"(?:(?<![\w.,)\]])[-−](?=\d))?(?:" + SPACED + r"|\d+(?:[.,]\d+)*)"
                    r"|\b(?=[IVX]{2,}\b)X{0,3}(?:IX|IV|V?I{0,3})\b")
NUMBER_WORDS = {
    "en": "zero one two three four five six seven eight nine ten eleven twelve thirteen "
          "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
    "es": "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce "
          "quince dieciseis diecisiete dieciocho diecinueve veinte".split(),
}
TENS = {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90, "hundred": 100, "thousand": 1000, "million": 1000000, "treinta": 30,
        "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
        "noventa": 90, "cien": 100, "ciento": 100, "mil": 1000, "millon": 1000000,
        "una": 1, "un": 1}


def figure_key(n):
    """The value a figure stands for, so the same figure written two ways matches and two
    different figures never do. Thousands separators go («1,990» = «1.990» = «1990», but
    only in groups of exactly three digits after a first digit that is not 0); a decimal
    comma is a decimal point («0,05» = «0.05»); «1.5» and «15» stay different, and so do
    «0.50» and «0.5», because the precision a paper reports is part of the figure."""
    n = n.replace("−", "-")
    sign = "-" if n.startswith("-") else ""
    n = n.lstrip("-")
    if not n[0].isdigit():
        return n
    return sign + _unsigned_key(n)


def _unsigned_key(n):
    if re.search(r"[ \u00a0\u202f]", n):  # «150 000», «1 234,5»
        return re.sub(r"[ \u00a0\u202f]", "", n).replace(",", ".")
    if re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,2}(?:\.\d{3})+", n):
        return n.replace(",", "").replace(".", "")
    return n.replace(",", ".")


THOUSAND = re.compile(r"\s+(?:mil|thousand)(?!\w)", re.I)


def figure_spans(text):
    """[(value, as written, start, end)] of every figure. «150 mil» and «150 thousand» are
    150000: a real try was refused for «150 mil millones» where the original has «150 000
    millones»."""
    out = []
    for m in NUMBER.finditer(text):
        key, end = figure_key(m.group(0)), m.end()
        word = THOUSAND.match(text, end)
        if word and re.fullmatch(r"[1-9]\d{0,2}", key):
            key, end = key + "000", word.end()
        out.append((key, text[m.start():end], m.start(), end))
    return out


def figures(text):
    """Counter of figure values, and the first spelling of each one in the text."""
    spelled, values = {}, collections.Counter()
    for key, written, _, _ in figure_spans(text):
        spelled.setdefault(key, written)
        values[key] += 1
    return values, spelled


def numbers_lost(original, variant):
    """Figures of the original that the variant has fewer times, once per missing
    occurrence: «2020» twice in the original and once in the variant is one «2020» lost.
    Only digits and numerals: «two or three days» is the concepts file's job."""
    have, _ = figures(variant)
    want, spelled = figures(original)
    return [spelled[k] for k, n in (want - have).items() for _ in range(n)]


# Counts written in words, for what a version adds: «teams of three agents» where the
# original never said three is an invented fact. «one» is left out (a pronoun as often as a
# number), and so is «once» (Spanish eleven, English «one time»).
WORD_VALUES = {w: str(i) for lang in NUMBER_WORDS.values() for i, w in enumerate(lang)
               if i >= 2 and w != "once"}
WORD_VALUES.update({w: str(v) for w, v in TENS.items() if v > 1})


def _counts_in_words(text):
    """Counter of the values written as words, and the first spelling of each."""
    # «150 mil» is part of the figure, and the «ciento» of «37 por ciento» is no hundred
    low = re.sub(r"(?<=\d)\s+(?:mil|thousand)(?!\w)|\bpor\s+ciento\b", " ", norm(text))
    found = [w for w in re.findall(r"[a-z]+", low) if w in WORD_VALUES]
    spelled = {}
    for w in found:
        spelled.setdefault(WORD_VALUES[w], w)
    return collections.Counter(WORD_VALUES[w] for w in found), spelled


def numbers_added(original, variant):
    """Figures the variant has more times than the original: an invented year, amount,
    percentage, or a count in words («teams of three agents» where the original had only
    «all three methods»). Digits and words are counted together, so «two» -> «2» is not new.
    Only additions: a paraphrase may drop a count in words («all three» -> «each»)."""
    have, spelled = figures(variant)
    want, _ = figures(original)
    have_w, spelled_w = _counts_in_words(variant)
    want_w, _ = _counts_in_words(original)
    extra = (have + have_w) - (want + want_w)
    return [spelled.get(k) or spelled_w[k] for k, n in extra.items() for _ in range(n)]


# What stands next to a figure and changes what it says. In a real run «throughput decreases
# by less than 0.5%» came back as «only a 0.5% reduction in throughput», a limit turned into
# a value, and two tries of three wrote «150 billion» for «$150 billion»: the figure was
# there, so every check passed.
CURRENCY = "$€£¥"
CURRENCY_WORDS = re.compile(
    r"\s*(?:(?:hundred|thousand|million|billion|trillion|mil|millones|billones|bn|mn|[km])\s+){0,2}"
    r"(?:(?:u\.?s\.?|us|american|canadian|australian)\s+)?"
    r"(?:dollars?|usd|euros?|eur|pounds?|gbp|sterling|yen|jpy|yuan|dolares|libras|yenes)(?!\w)", re.I)
_FIGURE = r"\d+(?:[.,]\d+)*"
_UPPER = (r"no\s+(?:more|greater|higher|larger)\s+than|not\s+(?:more|greater|higher|larger)\s+than|"
          r"(?:do|does|did|will|would|can|could|should|must)\s+not\s+exceed|not\s+exceed(?:ing)?|"
          r"less\s+than|fewer\s+than|as\s+(?:many|much)\s+as|lower\s+than|smaller\s+than|below|at\s+most|up\s+to|within|"
          r"(?:(?:below|under|within)\s+)?(?:an?\s+|the\s+|its\s+)?(?:[a-z-]+\s+)?(?:maximum|limit|cap|ceiling)\s+of|"
          r"(?:maximum|limit|maximo|limite)(?:\s+[\w'’-]+){0,7}?\s+(?:is|was|es|era|fue)|"
          r"(?:por\s+debajo\s+del\s+)?(?:limite|tope)\s+de|(?<!al\s)menos\s+del?|menor\s+(?:que|al?)|inferior\s+al?|como\s+maximo|"
          r"no\s+mas\s+del?|por\s+debajo\s+del?|un\s+maximo\s+del?|(?<!\d\s)hasta")
_LOWER = (r"no\s+(?:less|fewer|lower|smaller)\s+than|not\s+(?:less|fewer|lower|smaller)\s+than|"
          r"more\s+than|greater\s+than|higher\s+than|larger\s+than|above|beyond|at\s+least|"
          r"in\s+excess\s+of|upwards?\s+of|exceed(?:s|ed|ing)?|a\s+minimum\s+of|minimum\s+of|"
          r"(?<!the\s)past|mas\s+alla\s+del?|mas\s+del?|mayor\s+(?:que|al?)|superior\s+al?|al\s+menos(?:\s+del?)?|"
          r"como\s+minimo(?:\s+del?)?|"
          r"por\s+encima\s+del?|un\s+minimo\s+del?|supera(?:n|r)?")
# «over 95%», «under $5»: only with a % or a currency sign, since «averaged over 10 runs»
# and «under 3 scenarios» are not limits.
BOUND_BEFORE = re.compile(
    r"(?<!\w)(?:(?P<upper>" + _UPPER + r")|(?P<lower>" + _LOWER + r")|(?P<loose>over|under))"
    r"\s+(?:(?:a|an|the|about|around|roughly|approximately|un|una|unos|unas|el|la|los|las)\s+)?"
    r"(?P<sign>[" + re.escape(CURRENCY) + r"]\s?)?(?P<fig>" + _FIGURE + r")(?P<pct>\s?%)?")
BOUND_SIGN = re.compile(r"(?:(?P<upper>[<≤]=?)|(?P<lower>[>≥]=?))\s*(?P<sign>[" + re.escape(CURRENCY)
                        + r"]\s?)?(?P<fig>" + _FIGURE + r")")  # «p < 0.001» -> «p = 0.001»
BOUND_AFTER = re.compile(
    r"(?P<fig>" + _FIGURE + r")\s?%?\s+(?:[a-z-]+\s+){0,2}?(?:(?P<upper>or\s+(?:less|fewer|lower|below)|"
    r"at\s+most|o\s+menos|como\s+maximo)|(?P<lower>or\s+(?:more|higher|greater|above)|"
    r"at\s+least|o\s+mas|como\s+minimo))(?!\w)"
    r"(?!\s+(?:del?\s+|un\s+|el\s+|an?\s+)*[" + re.escape(CURRENCY) + r"]?\s?\d)")  # «5 and at most 9»: it is the 9's


def bounds(text, loose=False):
    """(Counter of (figure value, «upper» or «lower»), their first spelling) for every
    figure with a limit before it («less than 0.5%», «at least 20 machines», «over 95%») or
    after it («0.5% or less»). With loose, «over 20 machines» counts too."""
    found, spelled = collections.Counter(), {}
    low = norm(text)
    for m in BOUND_BEFORE.finditer(low):
        side = "upper" if m.group("upper") else "lower" if m.group("lower") else None
        if side is None:  # over, under
            if not (loose or m.group("sign") or m.group("pct")):
                continue
            side = "lower" if m.group("loose") == "over" else "upper"
        key = (figure_key(m.group("fig")), side)
        found[key] += 1
        spelled.setdefault(key, " ".join(m.group(0).split()))
    for m in [*BOUND_AFTER.finditer(low), *BOUND_SIGN.finditer(low)]:
        key = (figure_key(m.group("fig")), "upper" if m.group("upper") else "lower")
        found[key] += 1
        spelled.setdefault(key, " ".join(m.group(0).split()))
    return found, spelled


def bounds_flipped(original, variant):
    """Limits that came back the other way round («at least 12%» -> «less than 12%»): the
    opposite claim, not a loose one, so a try that does it is never used."""
    out = []
    for loose in (False, True):  # «women over 60» -> «women under 60» has no % and no «than»
        want, spelled_o = bounds(original, loose)
        have, spelled_v = bounds(variant, loose)
        for k in want:
            back = (k[0], {"upper": "lower", "lower": "upper"}[k[1]])
            # «the cost over 24 h» and «the cost within 24 h» are one period
            period = loose and any(re.match(r"within|up\s+to|hasta", x) for x in (spelled_o[k], spelled_v.get(back, "")))
            if not have[k] and have[back] and not want[back] and not period:
                out.append(f"«{spelled_o[k]}» became «{spelled_v[back]}»")
    return list(dict.fromkeys(out))


def limits_lost(original, variant):
    """The changes of bound_changes that take a limit away: a new one («20 machines» -> «up to
    20») is to be read, and no reason to refuse a try."""
    return [x for x in bound_changes(original, variant) if not x.endswith("did not set")]


def bound_changes(original, variant):
    """What changed in the limits on figures the variant still has: a limit turned round, one
    that is gone («less than 0.5%» -> «0.5%»: a bound became a value), or one the original
    never set."""
    want, spelled_o = bounds(original)
    have, spelled_v = bounds(variant)
    flipped = bounds_flipped(original, variant)
    if flipped:
        lo, lv = bounds(original, True)[0], bounds(variant, True)[0]
        turned = {k[0] for k in lo if not lv[k]} & {k[0] for k in lv if not lo[k]}
        want = collections.Counter({k: n for k, n in want.items() if k[0] not in turned})
        have = collections.Counter({k: n for k, n in have.items() if k[0] not in turned})
    figs_o, figs_v = figures(original)[0], figures(variant)[0]
    # «fewer than 20 machines» -> «under 20 machines»: loose words answer for a real limit
    out = [f"«{spelled_o[k]}» lost its limit" for k in want - bounds(variant, True)[0] if figs_v[k[0]]]
    out += [f"«{spelled_v[k]}» is a limit the original did not set"
            for k in have - bounds(original, True)[0] if figs_o[k[0]]]
    out = flipped + out
    return out


def currency_lost(original, variant):
    """Figures of the original that lost their currency sign («$150 billion» -> «150
    billion»), as written. A figure with the currency in words after it («150 billion
    dollars», «150 USD») has not lost it; a figure that is gone is numbers_lost's."""
    sign = r"([" + re.escape(CURRENCY) + r"])\s?(" + _FIGURE + r")"
    want, spelled = collections.Counter(), {}
    for m in re.finditer(sign, original):
        key = (m.group(1), figure_key(m.group(2)))
        want[key] += 1
        spelled.setdefault(key, m.group(1) + m.group(2))
    have = collections.Counter((m.group(1), figure_key(m.group(2)))
                               for m in re.finditer(sign, variant))
    figs = figures(variant)[0]
    out = []
    for (mark, value), n in (want - have).items():
        in_words = sum(1 for m in re.finditer(_FIGURE, variant)
                       if figure_key(m.group(0)) == value and CURRENCY_WORDS.match(variant[m.end():]))
        out += [spelled[(mark, value)]] * max(0, min(n, figs[value]) - in_words)
    return out


PERCENT_WORDS = re.compile(r"\s+(?:percent|per\s+cent|por\s+ciento|porciento)\b", re.I)


# «from 12 to 41%», «5-10 %», «entre el 5 y el 10 %»: the first figure of a range in the
# variant has its sign at the end
PERCENT_RANGE = re.compile(r"\s*(?:(to|al?|-|–|—)|and|y)\s*(?:el\s+|un\s+)?\d+(?:[.,]\d+)*\s?%")
BETWEEN = re.compile(r"(?:between|entre)\s+(?:el\s+|un\s+)?$", re.I)


def percent_lost(original, variant):
    """Figures of the original that lost their % («18,4 %» -> «18,4»), as written. Not one
    with the sign in words after it («18,4 por ciento») or in a range («from 12 to 41%»),
    nor one that is gone."""
    def count(text, ranges=False):
        signed, bare = collections.Counter(), collections.Counter()
        for key, _, start, end in figure_spans(text):
            after = text[end:]
            first = PERCENT_RANGE.match(after) if ranges else None
            (signed if re.match(r"[ \u00a0\u202f]?%", after) or PERCENT_WORDS.match(after)
             or (first and (first.group(1) or BETWEEN.search(text[:start]))) else bare)[key] += 1
        return signed, bare
    (want, had), (have, bare) = count(original), count(variant, ranges=True)
    _, spelled = figures(original)
    return [spelled[k] + "%" for k, n in (want - have).items()
            for _ in range(max(0, min(n, bare[k] - had[k])))]


# Unaccented words that are words of their own: «practica» (a verb) is not «práctica»
# misspelled. First persons («calculo», «numero») are not here: a paper does not use them.
OWN_WORDS = set("""mas el tu si mi te se de aun solo este esta esa ese aquel como que cual quien
donde cuando cuanto practica practicas publica publicas critica criticas continua continuas valida
validas medica especifica especificas limite limites hacia seria serias varia varias sabia sabias
tenia periodo periodos video videos diesel""".split())


def accents_dropped(original, variant, spanish=None):
    """[(as the original writes it, as the variant does)] for the words the variant writes
    without their accent: the original writes them only with it («energía» -> «energia»), or
    they end in «-cion», which no Spanish word does. The model wrote a whole list item that
    way in a real run, and names too («Martinez»); concepts and figures ignore accents, so
    every check passed. A form that is a word of its own is left out («aumentó» -> «un
    aumento»)."""
    words = lambda t: re.findall(r"[^\W\d_]+", t)  # noqa: E731
    bare = lambda w: norm(w) == w.lower()  # noqa: E731
    before = words(original)
    plain = {w.lower() for w in before if bare(w)}
    accented = {}
    for w in before:
        if not bare(w):
            accented.setdefault(norm(w), w)
    if spanish is None:
        spanish = any(k.endswith("cion") for k in accented)
    out = []
    for w in dict.fromkeys(words(variant)):
        low = w.lower()
        if not bare(w) or low in plain or low in OWN_WORDS:
            continue
        full = accented.get(low)
        if full and not re.search(r"[áéíóú]$", full.lower()):
            out.append((full if w[:1].isupper() == full[:1].isupper() else
                        full[:1].upper() + full[1:] if w[:1].isupper() else full.lower(), w))
        elif spanish and low.endswith("cion"):
            out.append((w[:-2] + "ón", w))
    return out


# Two spellings of one word that a suffix does not explain: Spain and Latin America.
VARIANTS = (("coste", "costo"), ("costes", "costos"), ("ordenador", "computadora"),
            ("ordenador", "computador"), ("ordenadores", "computadoras"),
            ("ordenadores", "computadores"), ("vídeo", "video"), ("vídeos", "videos"),
            ("diésel", "diesel"), ("período", "periodo"), ("períodos", "periodos"))
PLUS_MINUS = re.compile(r"(?:±|\+\s?/?\s?[-−–])\s*$")
SPREAD = re.compile(r"plus\s+or\s+minus|mas\s+o\s+menos|standard\s+(?:deviation|error)|desviacion|error\s+estandar"
                    r"|(?<!\w)(?:sd|se|sem|std)(?!\w)")


def spread_lost(original, variant):
    """Figures of the original that lost their ± («3,768 ± 212» -> «3,768 (212)»): the reader
    no longer knows what 212 is. Not one that is called a standard deviation or error."""
    def spreads(text):
        return {key: written for key, written, start, _ in figure_spans(text)
                if PLUS_MINUS.search(text[max(0, start - 6):start])}
    want, have, there = spreads(original), spreads(variant), figures(variant)[0]
    if SPREAD.search(norm(variant)) and not SPREAD.search(norm(original)):
        return []
    return [f"± {written}" for key, written in want.items() if key not in have and there[key]]


# What a figure of a results section says besides its value: its unit, whether it is a rise or
# a fall, and whose it is. «2 ms» -> «2 s», «reduced the cost by 4.2%» -> «increased …» and
# «$3,768 for DDQN and $4,021 for MILP» with the two amounts swapped kept every figure, so
# they passed every check.
UNITS = {}
for _names in ("ms millisecond milliseconds milisegundo milisegundos", "us µs microsecond microseconds",
               "ns nanosecond nanoseconds nanosegundo nanosegundos", "s sec secs second seconds segundo segundos", "min mins minute minutes minuto minutos",
               "h hr hrs hour hours hora horas", "day days dia dias", "week weeks semana semanas",
               "month months mes meses", "year years yr yrs ano anos", "w watt watts vatios",
               "kw kilowatt kilowatts kilovatios", "mw megawatt megawatts megavatios", "gw", "wh", "kwh",
               "mwh", "gwh", "twh", "v volt volts voltios", "kv", "hz", "khz", "mhz", "ghz", "kb", "mb", "gb", "tb",
               "mg", "g gram grams gramo gramos", "kg", "t ton tons tonne tonnes tonelada toneladas",
               "mm", "cm", "m meter meters metre metres metro metros", "km", "ml", "l liter liters litro litros",
               "nm nanometer nanometers nanometre nanometres nanometro nanometros",
               "um µm micrometer micrometers micrometre micrometres micron microns micra micras",
               "ug µg microgram micrograms microgramo microgramos", "ng", "ul µl microliter microliters microlitre "
               "microlitres microlitro microlitros", "ev electronvolt electronvolts electronvoltio electronvoltios",
               "kev", "k kelvin kelvins", "°c celsius", "°f fahrenheit", "pa pascal pascals", "kpa", "mpa", "gpa", "bar bars",
               "a ampere amperes amp amps amperio amperios", "ma milliamp milliamps milliampere milliamperes", "ah", "mah",
               "mt", "mol mole moles", "mmol", "umol µmol", "molar", "j joule joules julio julios", "kj", "mj", "gj",
               "n newton newtons", "kn", "db", "rpm", "fps", "kbps", "mbps", "gbps",
               "million millions millon millones", "billion billions", "trillion trillions"):
    UNITS.update({_n.replace("µ", "μ"): _names.split()[0] for _n in _names.split()})  # as norm() leaves «µ»
_UNIT_WORD = "(?:" + "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True)) + ")"
# «150.3 mAh/g», «150.3 mAh g⁻¹», «2 kWh per day»: what it is divided by is part of the unit
_UNIT = re.compile(rf"[\s\u00a0\u202f-]?({_UNIT_WORD})(?!\w)(?:(?:\s?/\s?|\s+(?:per|por)\s+)({_UNIT_WORD})(?!\w)|"
                   rf"[\s·.]?({_UNIT_WORD})(?:\^?\{{?-1\}}?|⁻¹)(?!\w))?")
CASED = {"mt", "mw", "mwh", "mj", "mpa", "nm", "mm", "um", "ma"}  # «MW» is not «mW», nor «nM» «nm»
CAPITAL = {"a", "k", "n", "j"}  # «5 A» is a current, «5 a day» is not


def _unit_of(written):
    """The unit as one name: «hours» and «h» are «h»; «mW» and «MW» are two."""
    low = norm(written).replace("µ", "μ")
    name = UNITS[low]
    if name in CASED and len(written) == len(name):
        if name in ("nm", "mm", "um"):  # nanometres or nanomolar
            return name[0] + "molar" if written[-1] == "M" else name
        return ("M" if written[0] == "M" else "m") + name[1:]
    return name


def figure_units(text):
    """{value: the units it is written with} («9.5 hours» and «9.5 h» are one unit)."""
    out = {}
    for key, _, start, end in figure_spans(text):
        after = unicodedata.normalize("NFC", text[end:end + 32]).translate(APOSTROPHES).replace("µ", "μ").replace("−", "-")
        m = _UNIT.match(norm(after)) if len(norm(after)) == len(after) else None
        if m and m.group(1) in CAPITAL and after[m.start(1)].islower():
            m = None
        if m and not (len(m.group(1)) < 3 and (text[:start].rstrip()[-1:] or " ") in CURRENCY):  # «$5 m»: millions
            per = 2 if m.group(2) else 3 if m.group(3) else None
            unit = _unit_of(after[m.start(1):m.end(1)])
            if per:
                unit += "/" + _unit_of(after[m.start(per):m.end(per)])
            out.setdefault(key, {})[unit] = after[m.start(1):m.end()]
    return out


def _same_unit(a, b):
    """«kWh/day» and a «kWh» whose «a day» the reader finds further on may be one unit."""
    return a == b or ("/" in a) != ("/" in b) and a.split("/")[0] == b.split("/")[0]


def unit_changes(original, variant):
    """Figures that came back with another unit («2 ms» -> «2 s», «$150 billion» -> «$150
    million»). A figure without a known unit in either version is not one."""
    a, b = figure_units(original), figure_units(variant)
    _, spelled = figures(original)
    return [f"«{spelled[k]} {next(iter(a[k].values()))}» became «{spelled[k]} {next(iter(b[k].values()))}»"
            for k in a if k in b and not any(_same_unit(x, y) for x in a[k] for y in b[k])]


# «5% more efficient» is no rise, «5% more energy» is
_PLAIN = r"(?!\s+[^\W\d_]+(?:ent|ant|ive|al|ful|able|ible|ly|ous|nte|iv[oa]s?|bles?)(?!\w))"
_UP = (r"increas\w*|ris(?:e|es|en|ing)|rose|gr(?:ow|ows|ew|own|owing|owth)|higher|more" + _PLAIN + r"|greater|larger|"
       r"climb\w*|aument\w*|increment\w*|crec\w+|sub(?:e|en|io|ieron|ido|ida)|mayor(?:es)?|mas" + _PLAIN + r"|superior(?:es)?")
_DOWN = (r"decreas\w*|redu[cj]\w+|f(?:all|alls|ell|allen|alling)|drop\w*|lower\w*|less" + _PLAIN + r"|fewer|smaller|declin\w*|"
         r"shr[iau]nk\w*|cuts?|cutting|disminu\w+|baja(?:n|ron|da|das)?|cae|caen|cayo|cayeron|caidas?|"
         r"menor(?:es)?|menos" + _PLAIN + r"|inferior(?:es)?|descen\w+")
_DIRECTION = re.compile(rf"(?<!\w)(?:(?P<up>{_UP})|(?P<down>{_DOWN}))(?!\w)")
_CLAUSE = re.compile(r"[;:]\s|[.!?]\s|,?\s(?:whereas|while|but|although|mientras|pero|aunque)\s")


def figure_directions(text):
    """{value: {«up» or «down»: the word}}: the word of its clause that makes the figure a
    rise or a fall, when each is the nearest to the other («63% less … and 18% more»). «less
    than 0.5%» is a limit, not a fall; a negated word («did not increase»), a clock time and
    a year are left out."""
    low = norm(text)
    if len(low) != len(text):  # a ligature or a composed letter: positions would not match
        text = low
    masked = low
    for m in BOUND_BEFORE.finditer(low):
        masked = masked[:m.start()] + " " * (m.start("fig") - m.start()) + masked[m.start("fig"):]
    for m in BOUND_AFTER.finditer(low):  # «un 12 % o más»
        masked = masked[:m.end("fig")] + " " * (m.end() - m.end("fig")) + masked[m.end():]
    cuts = [0] + [m.end() for m in _CLAUSE.finditer(masked)] + [len(masked)]
    spans = [(key, start, end) for key, _, start, end in figure_spans(text)
             if not re.match(r":\d", text[end:end + 2]) and not re.search(r"\d:$", text[:start])
             and not re.fullmatch(r"(?:19|20)\d\d", key)]
    gap = lambda m, start, end: m.start() - end if m.start() >= end else start - m.end()  # noqa: E731
    out = {}
    for a, b in zip(cuts, cuts[1:]):
        here = [s for s in spans if a <= s[1] < b]
        words = [m for m in _DIRECTION.finditer(masked, a, b)
                 if not re.search(rf"(?<!\w)(?:{NEGATIONS})\s+(?:\w+\s+)?$",
                                  masked[max(a, m.start() - 30):m.start()])]
        for key, start, end in here:
            m = min(words, key=lambda w: gap(w, start, end), default=None)
            if m and gap(m, start, end) <= 60 and all(
                    gap(m, start, end) <= gap(m, s, e) for _, s, e in here):
                out.setdefault(key, {}).setdefault(m.lastgroup, m.group(0))
    return out


def direction_changes(original, variant):
    """Figures that were a fall and came back as a rise, or the other way round."""
    a, b = figure_directions(original), figure_directions(variant)
    _, spelled = figures(original)
    return [f"{spelled[k]}: «{next(iter(a[k].values()))}» became «{next(iter(b[k].values()))}»"
            for k in a if k in b and len(a[k]) == len(b[k]) == 1 and set(a[k]) != set(b[k])]


_SIGNIFICANT = re.compile(
    r"(?<!\w)(?P<no>(?:not|non|no|nor|never|without|sin|ni|neither|nunca|cannot|didn't|wasn't|isn't)"
    r"(?:\s+|-)(?:[\w-]+\s+){0,3}?|in)?significa(?:nt|nce|tiv|cion\s+estad)\w*")
_P_VALUE = re.compile(r"(?<![<>=≤≥])\s*[<>=≤≥]\s*(0?[.,]\d+)")


def significance_changes(original, variant):
    """p-values that came back on the other side of «significant»: «smaller but still
    significant (p = 0.012)» -> «not significant but still smaller (p = 0.012)», in a real
    try that every check passed. Without a p-value, as many findings turned one way as were
    lost the other."""
    def read(text):
        sides, count = {}, collections.Counter()
        for s in _SENTENCES.split(text):
            for part in re.split(r"[;:]\s|,?\s(?:whereas|while|mientras|although|aunque)\s", norm(s)):
                said = [(m.start(), "not significant" if m.group("no") else "significant")
                        for m in _SIGNIFICANT.finditer(part)]
                count.update(side for _, side in said)
                for m in _P_VALUE.finditer(part):
                    if said:
                        sides.setdefault(m.group(1).lstrip("0").replace(",", "."), set()).add(
                            min(said, key=lambda x: abs(x[0] - m.start()))[1])
        return sides, count
    (a, ca), (b, cb) = read(original), read(variant)
    out = [f"p {k if k[0] != '.' else '0' + k}: «{next(iter(a[k]))}» became «{next(iter(b[k]))}»"
           for k in a if k in b and len(a[k]) == len(b[k]) == 1 and a[k] != b[k]]
    yes, no = cb["significant"] - ca["significant"], cb["not significant"] - ca["not significant"]
    if not out and not a and yes * no < 0:
        out.append("«not significant» became «significant»" if yes > 0 else
                   "«significant» became «not significant»")
    return out


def result_changes(original, variant, terms=()):
    """What a reader would call another result, with every figure in place: another unit, a
    fall that is a rise, a finding that is significant or not, two values that changed
    places. No try that does it is used."""
    return (unit_changes(original, variant) + direction_changes(original, variant)
            + significance_changes(original, variant)
            + [x for x in order_changes(original, variant, terms) if x.endswith("they changed places")])


_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡(\[«\"“])")


def _kinds(sentence):
    """[(value, kind, position)] of the figures that appear once in the sentence; the kind is
    «$», «%», a unit or a bare number: only figures of one kind can change places."""
    spans = figure_spans(sentence)
    units, seen = figure_units(sentence), collections.Counter(k for k, _, _, _ in spans)
    out = []
    for key, _, start, end in spans:
        if seen[key] == 1:
            before, after = sentence[:start].rstrip()[-1:], sentence[end:end + 2].strip()[:1]
            kind = before if before in CURRENCY and before else "%" if after == "%" else \
                next(iter(units.get(key, {})), "")
            out.append((key, kind, start))
    return out


# The word before a figure that says which of the two it is: «from 1,150 to 1,145» and «to
# 1,145 from 1,150» are one change, «from 1,145 to 1,150» another.
_ROLES = (("from", r"from|desde|del?"), ("to", r"to|hasta|al?"),
          ("than", r"with|against|versus|vs\.?|than|instead\s+of|rather\s+than|frente\s+al?|que|en\s+lugar\s+de"))


def _role(low, at):
    before = low[:at].rstrip("$€£¥ \u00a0")
    return next((name for name, rx in _ROLES if re.search(rf"(?<!\w)(?:{rx})(?:\s+(?:the|an?|los|las|un))?$",
                                                         before)), None)


def _around(low, at, other):
    """The beginnings of the content words within 45 characters of a figure, up to the other."""
    a, b = max(0, at - 45), at + 55
    a, b = (max(a, other), b) if other < at else (a, min(b, other))
    return {w[:5] for w in re.findall(r"[^\W\d_]{5,}", low[a:b])}


def order_changes(original, variant, terms=()):
    """Pairs of figures of one kind whose values changed places: «$3,768 for DDQN and $4,021
    for MILP» -> «$4,021 for DDQN and $3,768 for MILP», «from 1,150 to 1,145» -> «from 1,145
    to 1,150». The order alone proves nothing (a sentence may be turned round whole): what
    tells is «from» and «to», the two names nearest to them, or the words around them, found
    beside the other figure. `terms` are the names: concepts and acronyms."""
    names = {norm(t) for t in terms} | {norm(a) for a in re.findall(r"\b[A-Z][A-Z0-9]{1,}\b", original)}
    names.discard("")
    after = [(norm(t), {v: (k, at) for v, k, at in _kinds(t)}) for t in _SENTENCES.split(variant)]
    _, spelled = figures(original)
    out = []

    def places(low):
        hits = {t: [m.start() for m in pattern(t).finditer(low)] for t in names}
        return {t: at[0] for t, at in hits.items() if len(at) == 1}
    for s in _SENTENCES.split(original):
        low, kinds = norm(s), _kinds(s)
        for kind in dict.fromkeys(k for _, k, _ in kinds):
            same = [(v, at) for v, k, at in kinds if k == kind]
            for (x, ox), (y, oy) in zip(same, same[1:]):
                hit = next(((t, f) for t, f in after if x in f and y in f), None)
                if not hit:
                    continue
                t, f = hit
                vx, vy = f[x][1], f[y][1]
                label = f"«{spelled[x]}» and «{spelled[y]}»: "
                was, now = (_role(low, ox), _role(low, oy)), (_role(t, vx), _role(t, vy))
                if any(r and r == n for r, n in zip(was, now)):
                    continue  # «from» is still the one it was
                if any(r and r == n for r, n in zip(was, now[::-1])) and was[0] != was[1]:
                    out.append(label + "they changed places")
                    continue
                a, b = places(low), places(t)
                pairs = [(abs(a[p] - ox) + abs(a[q] - oy), p, q) for p in a for q in a
                         if p in b and q in b and a[p] < a[q] and b[p] != b[q]]
                if pairs:
                    _, p, q = min(pairs)
                    if (vx > vy) != (b[p] > b[q]):
                        out.append(label + ("they changed places" if vx > vy else "the names around them did"))
                    continue
                wx, wy = _around(low, ox, oy), _around(low, oy, ox)
                wx, wy = wx - wy, wy - wx
                nx, ny = _around(t, vx, vy), _around(t, vy, vx)
                if vx > vy and len(wx & ny - nx) + len(wy & nx - ny) > len(wx & nx) + len(wy & ny):
                    out.append(label + "they changed places")
    return list(dict.fromkeys(out))


# What a methods section turns on besides its figures: to whom, when, in what order, how often.
_ONLY = re.compile(r"(?<!\w)(?:only|solely|exclusively|alone|just|solo|solamente|unicamente|exclusivamente)(?!\w)")
_EXCEPT = re.compile(r"(?<!\w)(?:unless|except|excluding|excluded|apart\s+from|other\s+than|all\s+but|tod[oa]s\s+menos|"
                     r"salvo|excepto|"
                     r"a\s+menos\s+que|a\s+no\s+ser\s+que)(?!\w)")
_WHEN = re.compile(r"(?<!\w)(?:(?P<before>before|prior\s+to|antes\s+del?|antes\s+de\s+que)|"
                   r"(?P<after>after|following|once|despues\s+del?|tras|una\s+vez))(?!\w)")
_EVERY = re.compile(r"(?<!\w)(?:every|each|per|once\s+every|cada|por\s+cada)\s+(" + _FIGURE + r")")
_STEP = re.compile(r"(?:^|[.;]\s+)(?:first|firstly|second|secondly|third|next|then|after\s+that|afterwards|finally|"
                   r"lastly|primero|segundo|tercero|luego|despues|a\s+continuacion|finalmente|por\s+ultimo)(?!\w)")
MONTHS = {m: i % 12 for i, m in enumerate(
    "january february march april may june july august september october november december enero febrero "
    "marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}
_MONTH = re.compile(r"\b(?:(?:[Jj]an|[Ff]ebr)uary|March|April|May(?=\s+(?:to|and|\d|-|–))|June|July|August|September|"
                    r"October|November|December|[Ee]nero|[Ff]ebrero|[Mm]arzo|[Aa]bril|[Mm]ayo|[Jj]unio|[Jj]ulio|"
                    r"[Aa]gosto|[Ss]eptiembre|[Oo]ctubre|[Nn]oviembre|[Dd]iciembre)\b")
# word beginnings; one for the other turns the sentence round
ANTONYMS = (("same", "different"), ("includ", "exclud"), ("remov", "kept|keep|retain"), ("accept", "reject"),
            ("maximi", "minimi"), ("positiv", "negativ"), ("known", "unknown"), ("online", "offline"),
            ("linear", "nonlinear|non-linear"), ("mism", "distint|diferent"), ("inclu", "exclu"),
            ("elimin", "conserv|mantuv"), ("acept", "rechaz"), ("conocid", "desconocid"),
            ("inside|within", "outside"), ("indoor", "outdoor"), ("above", "below"), ("charg", "discharg"),
            ("import(?:s|ed|ing)?(?!\\w)", "export"), ("buy|bought|purchas", "sell|sold"), ("supervis", "unsupervis"),
            ("symmetr", "asymmetr"), ("stable", "unstable"), ("possible", "impossible"), ("summer", "winter"),
            ("upstream", "downstream"), ("short-term", "long-term"), ("strong", "weak"), ("agree", "disagree"),
            ("dentro", "fuera"), ("encima", "debajo"), ("carg", "descarg"), ("compr(?:a|o|e)", "vend|venta"),
            ("underestimat", "overestimat"), ("voluntar", "mandator|compulsor|obligator"),
            ("slow(?:s|ed|ing)?(?!\\w)", "accelerat|speed(?:s|ed|ing)?\\s+up"), ("subestim", "sobreestim|sobrestim"),
            ("supervisad", "no\\s+supervisad"), ("estable", "inestable"), ("posible", "imposible"), ("verano", "invierno"),
            ("a\\s+corto\\s+plazo", "a\\s+largo\\s+plazo"), ("fuerte", "debil"))


def _words(text):
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", text)
            if w not in ("that", "this", "with", "from", "were", "have", "been", "when", "then", "para", "este", "esta")}


def _orders(text):
    """[(what comes first, what comes after)] as sets of word beginnings, for every «A before
    B», «before B, A» and «B after A»."""
    out = []
    for s in _SENTENCES.split(text):
        low = norm(s)
        for m in _WHEN.finditer(low):
            left, right = low[:m.start()], low[m.end():]
            if len(left.split()) < 2 and "," in right:  # «Before training, we removed…»
                right, left = right.split(",", 1)
            else:
                left, right = re.split(r"[;:]", left)[-1], re.split(r"[;:,]", right)[0]
            a, b = _words(left), _words(right)
            a, b = a - b, b - a
            if a and b:
                out.append((a, b) if m.group("before") else (b, a))
    return out


def method_changes(original, variant):
    """What a reader who repeats the experiment would do otherwise: an «only» or an «unless»
    that is gone, «before» for «after», «every 1,000 steps» that is once, a month, the order
    of the steps, a word for its opposite. To read, not to refuse: there are many ways to say
    each of them."""
    o, v = NOT_NEGATING.sub(" ", norm(original)), NOT_NEGATING.sub(" ", norm(variant))
    out = []
    if len(_ONLY.findall(o)) > len(_ONLY.findall(v)):
        out.append(f"«{_ONLY.search(o).group(0)}» is gone")
    if len(_EXCEPT.findall(o)) > len(_EXCEPT.findall(v)) and \
            sum(negations(variant).values()) <= sum(negations(original).values()):
        out.append(f"«{_EXCEPT.search(o).group(0)}» is gone")
    for a, b in _orders(original):
        for c, d in _orders(variant):
            if len(a & d) + len(b & c) > len(a & c) + len(b & d) and a & d and b & c:
                out.append("what comes before and after was turned round")
    figs = figures(variant)[0]
    kept = {figure_key(x) for x in _EVERY.findall(v)} | {
        figure_key(x) for x in re.findall(rf"({_FIGURE})[\s-]+\w+\s+(?:intervals?|apart)", v)}
    out += [f"«every {x}» is no longer a frequency" for x in _EVERY.findall(o)
            if figure_key(x) not in kept and figs[figure_key(x)]]
    mo, mv = ([MONTHS[norm(x)] for x in _MONTH.findall(t)] for t in (original, variant))
    names = {MONTHS[norm(x)]: x for t in (variant, original) for x in _MONTH.findall(t)}
    gone, new = [m for m in dict.fromkeys(mo) if m not in mv], [m for m in dict.fromkeys(mv) if m not in mo]
    if gone and new:
        out.append(f"«{names[gone[0]]}» became «{names[new[0]]}»")
    has = lambda stems, t: re.search(rf"(?<!\w)(?:{stems})", t)  # noqa: E731
    out += [f"«{has(x, o).group(0)}…» became «{has(y, v).group(0)}…»" for a, b in ANTONYMS for x, y in ((a, b), (b, a))
            if has(x, o) and not has(y, o) and has(y, v) and not has(x, v)]
    if len(_STEP.findall(o)) >= 3:
        steps = [_words(norm(s)) for s in _SENTENCES.split(original)]
        at = []
        for i, words in enumerate(steps):
            own = words - set().union(*(w for j, w in enumerate(steps) if j != i))
            hits = sorted(m.start() for w in own for m in [re.search(rf"(?<!\w){w}", v)] if m)
            at.append(hits[len(hits) // 2] if len(hits) > 1 else None)
        known = [x for x in at if x is not None]
        if known != sorted(known):
            out.append("the steps are in another order")
    return list(dict.fromkeys(out))


SPELLING = ((r"isation", "ization"), (r"ise", "ize"), (r"ised", "ized"), (r"ises", "izes"),
            (r"ising", "izing"), (r"yse", "yze"), (r"ysed", "yzed"), (r"our", "or"),
            (r"tre", "ter"), (r"lling", "ling"), (r"lled", "led"), (r"ogue", "og"))


def spelling_changes(original, variant):
    """[(original word, new word)] where the variant spells a word of the original the
    other way («optimization» -> «optimisation», «coste» -> «costo»): the model writes
    British or American spelling, and the Spanish of Spain or of America, at random, and a
    paper keeps one."""
    words = lambda t: set(re.findall(r"[^\W\d_]+", t.lower()))
    before, after = words(original), words(variant)
    out = []
    for w in sorted(after - before):
        out += [(x, w) for pair in VARIANTS for x, y in (pair, pair[::-1]) if y == w and x in before]
        for a, b in SPELLING:
            for x, y in ((a, b), (b, a)):
                if w.endswith(x) and len(w) > len(x) + 2:
                    other = w[: -len(x)] + y
                    if other in before and (other, w) not in out:
                        out.append((other, w))
    return out


SMALL_WORDS = {"of", "and", "the", "for", "to", "in", "on", "a", "an", "de", "del", "la", "el",
               "los", "las", "y", "en", "por", "para"}
ACRONYM = re.compile(r"\(([A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*?)s?(?=[,;)])")


def definitions(text):
    """[(long form, acronym)] the text defines, like «Markov Decision Process (MDP)» or
    «a large language model (LLM, Claude…)»: the words before the bracket whose initials
    spell the acronym. A rewrite that keeps «LLM» and drops «large language model» has lost
    the definition a paper must give at first use."""
    found = []
    for m in ACRONYM.finditer(text):
        acr = m.group(1)
        letters = [c.lower() for c in acr if c.isalpha() and (c.isupper() or c.isdigit())] or \
            [c.lower() for c in acr if c.isalpha()]
        words = re.findall(r"[\w’'-]+", text[max(0, m.start() - 160):m.start()])
        for n in range(1, min(len(words), len(letters) + 4) + 1):
            tail = words[-n:]
            initials = [p[0].lower() for w in tail if w.lower() not in SMALL_WORDS
                        for p in w.split("-") if p]
            if initials == letters and tail[0].lower() not in SMALL_WORDS:
                long_form = " ".join(tail)
                if (long_form, acr) not in found:
                    found.append((long_form, acr))
                break
    return found


YEAR = r"(?:1[89]\d{2}|20\d{2})[a-z]?"
UPPER = "A-ZÀ-ÖØ-ÞŁŚŠŹŽŻČĆŘŐŰĞŞ"  # capitals that start a surname: Álvarez, Øster, Šimić
SURNAME = r"(?:(?:van|von|de|del|der|da|di|du|le|la|dos)\s+)*[" + UPPER + r"][\w'’-]+"
AUTHORS = (SURNAME + r"(?:\s*,\s*" + SURNAME + r")*(?:\s*,?\s*(?:and|&|y|e)\s+" + SURNAME
           + r")?(?:\s+et\s+al\.?)?(?:['’]s?)?")
NARRATIVE = re.compile(r"(" + AUTHORS + r")\s+\(" + YEAR + r"(?:[,;]\s*(?:pp?\.\s*)?\d+(?:[–-]\d+)?)?\)")
# The same with a number or a \cite, as engineering papers do: «Zhang et al. [12] schedule»,
# «Hu and Chen~\cite{hu2022}», «Zhang \emph{et al.}~\cite{…}». One capitalized word before a
# number is not enough («Markov [3]»): it takes «et al.» or two surnames.
_ET_AL = r"\s+(?:\\(?:emph|textit)\{|[*_])?et\s+al\.?[}*_]?"
NARRATIVE_NUMBER = re.compile(
    r"(" + SURNAME + r"(?:\s*,\s*" + SURNAME + r")*(?:\s*,?\s*(?:and|&|y|e)\s+" + SURNAME
    + r"(?:" + _ET_AL + r")?|" + _ET_AL + r")(?:['’]s?)?)[\s~]*(?=\[\d|\\cite)")
# «(Smith et al., 2020; Lee, 2019)»: a citation in brackets, which reaches the model as one
# piece it cannot change (rewrite.py), so its names are not concepts a rewrite can lose.
PARENTHETICAL = (r"\((?=[^()]*[" + UPPER + r"][\w'’-])(?=[^()]*\b" + YEAR + r"\b)[^()]{3,250}\)")
NOT_NAMES = set("""however recently similarly likewise moreover furthermore additionally conversely
notably specifically thus therefore hence indeed also finally first second third later earlier
previously subsequently overall together instead meanwhile here there this these those that the
in on at as by for from of to with following according since after before during while when where
which our we et al además asimismo también recientemente igualmente posteriormente finalmente
primero según como desde para por con en el la los las un una""".split())


def cited_authors(text):
    """[(citation, surname)] of every narrative citation («Wang (2021) reports», «Lee and
    Park (2019)», «Smith et al. (2020, p. 4)»): the model sees them as words, since a lone
    placeholder in the middle of a sentence came back as «… are noisy [3]», and its year
    is a figure; a try that drops a surname loses who said it. Cited by number too («Zhang
    et al. [12]», «Hu and Chen~\\cite{hu2022}»)."""
    found = []
    for m in sorted([*NARRATIVE.finditer(text), *NARRATIVE_NUMBER.finditer(text)],
                    key=lambda m: m.start()):
        names = [n for n in re.findall(r"[%s](?:['’][%s])?[\w-]+" % (UPPER, UPPER), m.group(1))
                 if norm(n) not in NOT_NAMES]  # «O’Brien» is one name
        cite = m.group(0)[m.group(0).find(names[0]):].strip(" ~") if names else ""  # «Recently, » left out
        for name in names:
            if (cite, name) not in found:
                found.append((cite, name))
    return found


def with_definitions(concepts, text):
    """The concepts plus every long form the text defines, and every author it cites by
    name. A concept that accepts the acronym instead («large language model | LLM») does
    not count: a paper still has to spell the long form out where it defines it, and a
    real run turned «a large language model (LLM, …)» into «an LLM»."""
    exact = {norm(variants[0]) for _, variants in concepts if len(variants) == 1}
    # a long form in the plural is found in the singular too: a real try was refused for
    # «battery energy storage system (BESS)» where the original had «systems»
    # and Spanish marks it in every word («redes neuronales» -> «red neuronal»)
    def singular(lf, ending):
        return " ".join(re.sub(ending, "", w) if len(w) > 3 else w for w in lf.split())
    extra = [(f"{lf} ({acr})", list(dict.fromkeys(
        [singular(lf, r"(?<=[^su])s$"), singular(lf, r"(?<=[^aeiou])es$|(?<=[aio])s$")])))
        for lf, acr in definitions(text) if norm(lf) not in exact]
    names = {norm(v) for _, variants in concepts for v in variants}
    extra += [(cite, [name]) for cite, name in cited_authors(text) if norm(name) not in names]
    return list(concepts) + extra


def short_name(path, width=18):
    base = path.replace("\\", "/").split("/")[-1]
    return base if len(base) <= width else base[: width - 1] + "…"


def main():
    ap = argparse.ArgumentParser(
        description="Checks that a rewrite keeps the content of the original."
    )
    ap.add_argument("original")
    ap.add_argument("variants", nargs="*")
    ap.add_argument("--concepts", "--conceptos", dest="concepts",
                    help="file with one concept per line")
    ap.add_argument("--word-limit", dest="word_limit", type=int, metavar="N",
                    help="fail if a version has more than N words (a journal's abstract limit)")
    ap.add_argument("--list", "--listar", dest="list", action="store_true",
                    help="show the concepts and exit")
    args = ap.parse_args()

    try:
        texts = {}
        for f in [args.original] + args.variants:
            # accents as letters and 60\% as 60% in LaTeX; a Word file's text, paragraph by paragraph
            raw = blocks.read(f)
            texts[f] = blocks.plain(raw, blocks.format_of(f))
            if f == args.original:
                prose = prose_to_rewrite(raw, blocks.format_of(f))
        concepts = (
            load_concepts(args.concepts)
            if args.concepts
            else extract_concepts(re.sub(PARENTHETICAL, " ", prose or texts[args.original]))
        )
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    source = "file " + args.concepts if args.concepts else "automatic extraction"
    if args.list or not args.variants:
        print(f"{len(concepts)} concepts ({source}):")
        if not args.concepts:
            print("  Heuristic: it misses names that only appear at the start of a sentence")
            print("  and lowercase concepts. Copy it to a file, complete it and use --concepts.")
            print("  Only from the prose that is rewritten: headings, tables, code, quotations")
            print("  and the references are copied as they are.")
        for name, variants in concepts:
            extra = f"   (or: {', '.join(variants[1:])})" if len(variants) > 1 else ""
            print(f"  - {name}{extra}")
        broken = broken_hyphens(prose or texts[args.original])
        if broken:
            print("\nWords split by a hyphen and a space, as a line break in a PDF leaves them: "
                  + ", ".join(f"«{b}»" for b in broken) + ". If each is one word, ask the user "
                  "whether to join it in the original before rewriting.")
        return 0

    concepts = with_definitions(concepts, texts[args.original])  # «Markov Decision Process (MDP)»
    if not concepts:  # figures, limits, negations and the rest are checked all the same
        print("No concepts to look for: the text names none by itself. List its terms in a file and "
              "pass --concepts.\n")

    files = list(dict.fromkeys([args.original] + args.variants))  # a file named twice counts once
    args.variants = [f for f in files if f != args.original]
    normalized = {f: norm(t) for f, t in texts.items()}
    print(f"Concepts: {len(concepts)} ({source})\n")
    print(f"{'concept':<30} " + " ".join(f"{short_name(f):>18}" for f in files))

    totals = {f: 0 for f in files}
    lost = {f: [] for f in files}
    for name, variants in concepts:
        pats = [pattern(v) for v in variants]
        row = []
        for f in files:
            hit = any(p.search(normalized[f]) for p in pats)
            totals[f] += hit
            if not hit:
                lost[f].append(name)
            row.append("ok" if hit else "LOST")
        print(f"{name[:30]:<30} " + " ".join(f"{v:>18}" for v in row))

    print("\nSUMMARY of fidelity:")
    failed = False
    for f in files:
        n = totals[f]
        pct = 100 * n / len(concepts) if concepts else 100
        mark = "" if n == len(concepts) else "   <-- review"
        print(f"  {short_name(f, 30):<30} {n}/{len(concepts)} = {pct:.0f}%{mark}")
        if f != args.original and n < len(concepts):
            failed = True

    if totals[args.original] < len(concepts):
        failed = True
        print(
            "\nERROR: the ORIGINAL does not contain every concept. The list does not match"
            " this text (or a variant is misspelled); fix it."
        )

    warnings, added_neg = [], []
    for f in args.variants:
        # counts: one lost of two shows; a negation with another word after it is neither
        added, missing = [], []
        for x, y in side_by_side(texts[args.original], texts[f]):
            more, fewer = negation_changes(x, y)
            added += more
            missing += fewer
        if missing:
            warnings.append((f, sorted(set(missing))))
        if added:
            added_neg.append((f, sorted(set(added))))
    if added_neg:
        print("\nNEGATIONS the version added (an inversion often starts here; read each one):")
        for f, a in added_neg:
            print(f"  {short_name(f, 30)}: " + ", ".join(f"«{x}»" for x in a))
    def by_paragraph(a, b):
        """Claim changes paragraph by paragraph: a hedge added in one does not hide one
        dropped in another."""
        pa = [x for x in re.split(r"\n[ \t]*\n", a.strip()) if x.strip()]
        pb = [x for x in re.split(r"\n[ \t]*\n", b.strip()) if x.strip()]
        if len(pa) != len(pb):
            return claim_changes(a, b)
        hedges, boosters = [], []
        for x, y in zip(pa, pb):
            h, bo = claim_changes(x, y)
            hedges += h
            boosters += bo
        return sorted(hedges), sorted(boosters)
    claims = [(f, *by_paragraph(texts[args.original], texts[f])) for f in args.variants]
    claims = [(f, h, b) for f, h, b in claims if h or b]
    if claims:
        print("\nCLAIM STRENGTH changed (a paper's claim made firmer is a changed claim; read each):")
        for f, hedges, boosters in claims:
            print(f"  {short_name(f, 30)}:"
                  + (f" hedges dropped {', '.join(f'«{x}»' for x in hedges)}" if hedges else "")
                  + (";" if hedges and boosters else "")
                  + (f" added {', '.join(f'«{x}»' for x in boosters)}" if boosters else ""))
    names = [v for _, vs in concepts for v in vs]
    flips = [(f, [c for x, y in side_by_side(texts[args.original], texts[f])
                  for c in comparison_changes(x, y, names)]) for f in args.variants]
    flips = [(f, c) for f, c in flips if c]
    if flips:
        print("\nCOMPARISONS that may have flipped (who outperforms whom? review.py shows where):")
        for f, changes in flips:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    limits = [(f, [c for x, y in side_by_side(texts[args.original], texts[f])
                   for c in bound_changes(x, y)]) for f in args.variants]
    limits = [(f, c) for f, c in limits if c]
    if limits:
        print("\nLIMITS on figures that changed (a bound that became a value is another result; "
              "read each):")
        for f, changes in limits:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    results = [(f, [c for x, y in side_by_side(texts[args.original], texts[f])
                    for c in unit_changes(x, y) + direction_changes(x, y) + significance_changes(x, y)
                    + order_changes(x, y, names)])
               for f in args.variants]
    results = [(f, c) for f, c in results if c]
    if results:
        print("\nRESULTS that may have changed, with every figure in place (another unit, a rise for "
              "a fall, values that changed places; read each):")
        for f, changes in results:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    methods = [(f, [c for x, y in side_by_side(texts[args.original], texts[f]) for c in method_changes(x, y)])
               for f in args.variants]
    methods = [(f, c) for f, c in methods if c]
    if methods:
        print("\nCONDITIONS, order or dates that may have changed (would a reader repeat the same "
              "steps? review.py shows where):")
        for f, changes in methods:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    quotes = [(f, quote_changes(texts[args.original], texts[f])) for f in args.variants]
    quotes = [(f, c) for f, c in quotes if c]
    if quotes:
        failed = True
        print("\nQUOTATIONS that changed (another author's words: put them back exactly, in quotation marks):")
        for f, changes in quotes:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    scopes = [(f, [c for x, y in side_by_side(texts[args.original], texts[f]) for c in scope_changes(x, y)])
              for f in args.variants]
    scopes = [(f, c) for f, c in scopes if c]
    if scopes:
        print("\nSCOPE that may have changed (how much, how binding, what causes what, a merit nobody "
              "claimed; read each):")
        for f, changes in scopes:
            print(f"  {short_name(f, 30)}: " + "; ".join(changes))
    if warnings:
        print("\nNEGATIONS from the original that no longer appear the same (review by hand):")
        print("  Many are legitimate rewordings. Look for the ones that change the meaning,")
        print("  like 'principle of non-contradiction' -> 'principle of contradiction'.")
        for f, missing in warnings:
            print(f"  {short_name(f, 30)}: " + ", ".join(f"«{x}»" for x in missing))

    count = {f: len([b for b in re.split(r"\n[ \t]*\n", t.strip()) if b.strip()])
             for f, t in texts.items()}
    split = [f for f in args.variants if count[f] != count[args.original]]
    if split:
        failed = True
        print(f"\nPARAGRAPHS: the original has {count[args.original]}; "
              + ", ".join(f"{short_name(f, 30)} has {count[f]}" for f in split) + ".")
        print("  A rewrite keeps the original's paragraphs: an abstract stays ONE paragraph.\n"
              "  Join them back (rewrite.py --max-words rewrites a long one in parts).")

    respelled = [(f, spelling_changes(texts[args.original], texts[f])) for f in args.variants]
    respelled = [(f, c) for f, c in respelled if c]
    if respelled:
        print("\nSPELLING switched between British and American, or Spain's and America's (put "
              "the original's back; a one-word fix each):")
        for f, changes in respelled:
            print(f"  {short_name(f, 30)}: " + ", ".join(f"«{a}» -> «{b}»" for a, b in changes))

    unaccented = [(f, accents_dropped(texts[args.original], texts[f])) for f in args.variants]
    unaccented = [(f, c) for f, c in unaccented if c]
    if unaccented:
        print("\nACCENTS dropped (put them back, a one-word fix each; then look for others near "
              "them that the original does not have):")
        for f, changes in unaccented:
            print(f"  {short_name(f, 30)}: " + ", ".join(f"«{b}» for «{a}»" for a, b in changes))

    words = {f: len(re.findall(r"\w+(?:[-'’]\w+)*", t)) for f, t in texts.items()}
    print("\nWORDS: " + ", ".join(
        f"{short_name(f, 30)} {words[f]}" + ("" if f == args.original else
                                             f" ({words[f] - words[args.original]:+d})")
        for f in files))
    over = [f for f in args.variants if args.word_limit and words[f] > args.word_limit]
    if over:
        failed = True
        print(f"  Over the limit of {args.word_limit}: " + ", ".join(short_name(f, 30) for f in over)
              + ". Regenerate the longest paragraph or cut a word or two by hand.")

    changed = []
    for f in args.variants:
        lost = numbers_lost(texts[args.original], texts[f])
        lost += [x + " (its sign)" for x in currency_lost(texts[args.original], texts[f])
                 + percent_lost(texts[args.original], texts[f]) + spread_lost(texts[args.original], texts[f])]
        added = numbers_added(texts[args.original], texts[f])
        if lost or added:
            changed.append((f, lost, added))
    if changed:
        failed = True
        print("\nFIGURES that changed (every number of the original must stay as it is):")
        for f, lost, added in changed:
            print(f"  {short_name(f, 30)}:"
                  + (f" lost {', '.join(lost)}" if lost else "")
                  + (";" if lost and added else "")
                  + (f" added {', '.join(added)}" if added else ""))
        print("  Put a lost figure back by hand (a one-word fix); an added one is a detail the\n"
              "  original never gave: remove it or regenerate that paragraph.")
    else:
        n = sum(figures(texts[args.original])[0].values())
        print(f"\nFIGURES: all {n} of the original are in every version, none added.")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
