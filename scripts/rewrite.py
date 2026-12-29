#!/usr/bin/env python3
"""Rewrite with a local BASE model (HIP), no API; on the CPU unless HUMANIZE_GPU is set.

Detectors mostly recognize the fingerprint of chat training: text from a base model
(without that training) looks human to them. HIP is Qwen3-4B-Base with a LoRA
adapter trained to paraphrase back toward human prose (Xu et al., 2026, «Base
Models Look Human To AI Detectors», arXiv:2605.19516; MIT code, Apache-2.0 adapter).

It was trained in English: left alone it translates Spanish into English. That is
why each paragraph starts with its first two original words, so the model keeps
writing in the language of the original.

A single pass per paragraph: with more passes the text drifts from the meaning. If
a paragraph loses a concept from --concepts or comes out truncated, it is retried;
if nothing works, the original is kept and a warning names the concept it kept losing.
HIP sometimes copies long stretches of the original word for word; a try that copies
more than --max-copied of its words in runs of 8+ words is retried too, and if every
try copies that much, the least copied one is kept and a warning is printed. A try
that drops a figure of the original (a year, an amount) is retried; if all do, the one
missing the fewest is kept and the warning names the figure to put back (a one-word fix).
A try that adds a figure the original never had, or changes one («0.50» -> «0.5», «1.5»
-> «15»), is never used.
A try that changes a URL, a link or `inline code` is never used.

Markdown is respected: code, tables, headings, quotations and HTML are kept as they are,
and a list is rewritten item by item, keeping its markers (scripts/blocks.py).

A LaTeX paper (.tex) is rewritten paragraph by paragraph too: the preamble, sections,
equations, figures, tables, theorems, comments and bibliography are kept byte for byte,
and inside a paragraph the model sees placeholders for math, citations, references and
every other command (scripts/latex.py). A try that loses, repeats or adds a placeholder is
not used, so $\\beta$, \\cite{…} or \\ref{…} cannot change.

Runs on CPU (-ngl 0) at low priority. About 30 s per paragraph on an M4 Mac, 1-3 min on
an older PC. HUMANIZE_GPU=1 puts the model on the GPU (a llama.cpp built for it, ~5 GB of
free GPU memory); HUMANIZE_GPU=20 puts only 20 of its 36 layers there. HUMANIZE_SERVER=1
loads the model once for the whole run, in llama.cpp's own server on 127.0.0.1, instead
of once per try; without llama-server, or if it fails, every try runs llama-completion.
HUMANIZE_SERVER=4 writes four tries at once, twice as fast on 4 cores, and keeps the most
faithful of those that pass.
Install first: python3 scripts/install_model.py  (about 4.6 GB in ~/.cache/humanizar-es/hip)

usage:
  python3 scripts/rewrite.py original.txt -o rewritten.txt --concepts concepts.txt
  python3 scripts/tells.py original.txt rewritten.txt
  python3 scripts/join.py rewritten.txt -o final.txt --concepts concepts.txt --pauses 2
"""
import argparse
import collections
import concurrent.futures
import copy
import difflib
import itertools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blocks  # noqa: E402
import check  # noqa: E402
import fix  # noqa: E402
import join  # noqa: E402
import latex  # noqa: E402
import tells  # noqa: E402
import word  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):  # so a Windows console does not choke on «» or ñ
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")

BASE = "Qwen3-4B-Base.Q8_0.gguf"
ADAPTER = "hip-qwen3-4b-base.gguf"
MODEL_FILES = (BASE, ADAPTER)


def _has_model(directory):
    return all(os.path.isfile(os.path.join(directory, f)) for f in MODEL_FILES)


def resolve_model_dir(environ=None, home=None):
    """Where the model lives: $HUMANIZE_MODEL_DIR (or the old $HUMANIZAR_HIP_DIR), else
    ~/.cache/humanizar-es/hip, the folder every version has used (the skill's name until
    3.4), so nobody downloads
    4.6 GB again."""
    environ = os.environ if environ is None else environ
    custom = environ.get("HUMANIZE_MODEL_DIR") or environ.get("HUMANIZAR_HIP_DIR")
    if custom:
        return custom
    return os.path.join(home or os.path.expanduser("~"), ".cache", "humanizar-es", "hip")


MODEL_DIR = resolve_model_dir()


def base_model_path(environ=None):
    """The base model: $HUMANIZE_BASE_MODEL, a GGUF of Qwen3-4B-Base the user already has (any
    quantization: the HIP adapter fits them all), or Qwen3-4B-Base.Q8_0.gguf in MODEL_DIR."""
    environ = os.environ if environ is None else environ
    return environ.get("HUMANIZE_BASE_MODEL") or os.path.join(MODEL_DIR, BASE)


def adapter_path(environ=None):
    """The HIP adapter: $HUMANIZE_ADAPTER, an adapter in GGUF for a bigger base model (it must
    be the one trained for that model: Qwen3-8B-Base, say), or hip-qwen3-4b-base.gguf."""
    environ = os.environ if environ is None else environ
    return environ.get("HUMANIZE_ADAPTER") or os.path.join(MODEL_DIR, ADAPTER)


def device_args(environ=None):
    """Where llama.cpp runs the model. The CPU by default: on a Mac the GPU froze the screen
    while the model ran. HUMANIZE_GPU=1 (or yes, on, all) puts every layer on the GPU;
    a number from 2 up puts that many of the 36 there, for a GPU with less than ~5 GB free.
    HUMANIZE_GPU_DEVICE=Vulkan1 (a name from `llama-completion --list-devices`) pins the run
    to that GPU, for a laptop that lists an integrated one too."""
    environ = os.environ if environ is None else environ
    gpu = environ.get("HUMANIZE_GPU", "").strip().lower()
    device = environ.get("HUMANIZE_GPU_DEVICE", "").strip()
    pin = ["-dev", device] if device else []
    if gpu in ("1", "yes", "on", "true", "all"):
        return ["-ngl", "99"] + pin
    if gpu.isdigit() and int(gpu) > 1:
        return ["-ngl", gpu] + pin
    return ["-ngl", "0", "-dev", "none"]


def build_prompt(paragraph, lead_words=2, lead=None, lang=None):
    """The format HIP was trained on, plus the first words of the paragraph so the
    model keeps writing in the language of the original. `lead` replaces those words:
    the original's own opening («Uno de los problemas más importantes…») ties the model
    to the stock sentence a detector flags; another opening («Desde la») frees it.
    In English, a paragraph that opens with a filler («Moreover, the…») leads with the
    words after it: HIP needs no lead to stay in English, and the filler is a tell."""
    if not lead:
        words = paragraph.split()
        filler = next((f for f in join.FILLERS.get(lang, ()) if paragraph.startswith(f)), None)
        if filler and len(words) > len(filler.split()) + lead_words:
            words = words[len(filler.split()):]
            if not join.keeps_capital(words[0], ()):
                words[0] = words[0][0].upper() + words[0][1:]
        lead = " ".join(words[:lead_words])
    prompt = f"<source_text>\n{paragraph.strip()}\n</source_text>\n\n<target_text>\n{lead}"
    return prompt, lead


def clean_output(lead, generated):
    text = (lead + generated).split("</target_text>")[0]
    return " ".join(text.split())


HOW_TO_INSTALL_LLAMA = ("On macOS or Linux: brew install llama.cpp. On Windows: winget install "
                        "llama.cpp and open a new terminal. Without brew or winget (a Linux server, "
                        "a cloud session): python3 scripts/install_model.py --build-llama builds it "
                        "from source (git, cmake and a C++ compiler; about 10 minutes on 4 cores). "
                        "If it is already installed in another folder, put its path in the "
                        "HUMANIZE_LLAMA variable.")


def built_llama_dir(model_dir=None):
    """Where install_model.py --build-llama clones and builds llama.cpp: inside the model
    folder, so everything the skill downloads lives in one place."""
    return os.path.join(model_dir or MODEL_DIR, "llama.cpp")


def built_binary(name, model_dir=None):
    """A tool of the llama.cpp built by --build-llama, or None: build/bin with make or Ninja,
    build/bin/Release with Visual Studio."""
    bin_dir = os.path.join(built_llama_dir(model_dir), "build", "bin")
    for folder in (bin_dir, os.path.join(bin_dir, "Release")):
        for exe in (name, name + ".exe"):
            path = os.path.join(folder, exe)
            if os.path.isfile(path):
                return path
    return None


def llama_binary():
    """llama-completion (or llama-cli, in old versions). Looks in HUMANIZE_LLAMA (or the old
    HUMANIZAR_LLAMA), in the PATH, on Windows in the winget folder, which does not reach the
    PATH until another terminal is opened, and last in the llama.cpp that
    install_model.py --build-llama built in the model folder."""
    custom = os.environ.get("HUMANIZE_LLAMA") or os.environ.get("HUMANIZAR_LLAMA")
    if custom:
        return custom if os.path.isfile(custom) else None
    paths = [None]
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        paths.append(os.path.join(local, "Microsoft", "WinGet", "Links"))
    for path in paths:
        for b in ("llama-completion", "llama-cli"):
            found = shutil.which(b, path=path)
            if found:
                return found
    return built_binary("llama-completion")


class LlamaError(RuntimeError):
    """llama.cpp exited with an error: a setup problem, not a bad paragraph."""


class WrongCPU(LlamaError):
    """llama.cpp stopped at an instruction this CPU does not have."""


# An illegal instruction: the signal, the same one through a shell, and Windows' code.
WRONG_CPU_CODES = (-4, 132, 0xC000001D)


def is_built_here():
    """True if the llama.cpp in use is the one --build-llama built in the model folder."""
    built = built_binary("llama-completion")
    return bool(built) and llama_binary() == built


def wrong_cpu_message(llama, built_here):
    return (f"{llama} seems to be built for another CPU: it stopped at an instruction this one "
            "does not have. " +
            ("A cloud session or a container can wake up on another machine. Build it again: "
             "python3 scripts/install_model.py --build-llama (about 10 minutes on 4 cores)."
             if built_here else
             "Update or reinstall llama.cpp, or put the path of another one in the HUMANIZE_LLAMA "
             "variable."))


def context_size(paragraph, generated):
    """Tokens of context for the prompt plus the output, with room to spare. A fixed 4096
    overflows on paragraphs of ~700+ words; Qwen3-4B takes 32k."""
    need = 2 * len(paragraph.split()) + generated + 256
    return max(4096, -(-need // 1024) * 1024)


def rewrite_paragraph(paragraph, threads=4, temperature=1.0, lead=None, lang=None):
    prompt, lead = build_prompt(paragraph, lead=lead, lang=lang)
    if SERVER is not None:
        generated = int(len(paragraph.split()) * 3) + 100
        out = SERVER.complete(prompt, generated, temperature, context_size(paragraph, generated))
        if out is not None:
            return clean_output(lead, out)
    # The prompt goes in a UTF-8 file and not on the command line: on Windows accents
    # and quotes get mangled when passed as an argument.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as fh:
        fh.write(prompt)
    try:
        with ONE_PROCESS:
            return clean_output(lead, _run_llama(fh.name, paragraph, threads, temperature))
    finally:
        os.remove(fh.name)


SERVER = None  # the llama-server of this run, with the model loaded (HUMANIZE_SERVER=1)
ONE_PROCESS = threading.Lock()  # llama-completion loads the whole model: never two at a time


def server_slots(environ=None):
    """Tries llama-server writes at once: HUMANIZE_SERVER=4 is four, 1 (or yes, on) one, and
    0 stands for no server. Each pass over the model then serves all of them."""
    value = (os.environ if environ is None else environ).get("HUMANIZE_SERVER", "").strip().lower()
    if value in ("yes", "on", "true"):
        return 1
    return min(int(value), 8) if value.isdigit() else 0


def at_once():
    """How many tries this run can write together now: one without a server."""
    return SERVER.slots if SERVER is not None and SERVER.proc.poll() is None else 1


def together(call, times):
    """The results of `times` calls made at once, in order."""
    if times == 1:
        return [call()]
    with concurrent.futures.ThreadPoolExecutor(times) as pool:
        return [f.result() for f in [pool.submit(call) for _ in range(times)]]


def server_binary():
    """llama-server next to llama-completion, or on the PATH; HUMANIZE_LLAMA_SERVER holds
    another path."""
    custom = os.environ.get("HUMANIZE_LLAMA_SERVER")
    if custom:
        return custom if os.path.isfile(custom) else None
    cli = llama_binary()
    if cli:
        for name in ("llama-server", "llama-server.exe"):
            path = os.path.join(os.path.dirname(cli), name)
            if os.path.isfile(path):
                return path
    return shutil.which("llama-server")


class Server:
    """llama.cpp's server with the model and the adapter loaded once: each try is then a
    request on 127.0.0.1, not a new process that reads 4.6 GB (and, on a GPU, copies them
    to it) before writing a word. Same sampling as llama-completion; a failure of any kind
    makes complete() return None, and the try runs llama-completion instead."""

    def __init__(self, binary, threads, context, slots=1):
        with socket.socket() as probe:  # a free port
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.context, self.slots = context, slots
        cmd = [binary, "-m", base_model_path(), "--lora", adapter_path(), *device_args(),
               "-t", str(threads), "-c", str(context * slots), "-np", str(slots),
               "--host", "127.0.0.1", "--port", str(self.port)]
        if binary.endswith(".py"):  # a fake server, for the tests
            cmd = [sys.executable] + cmd
        extra = {}
        if os.name == "nt":
            extra["creationflags"] = subprocess.BELOW_NORMAL_PRIORITY_CLASS
        elif shutil.which("nice"):
            cmd = ["nice", "-n", "15"] + cmd
        self.log = tempfile.TemporaryFile()
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, **extra)
        # no proxy for 127.0.0.1, whatever HTTP_PROXY says
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def ready(self, timeout=600):
        """True once the model is loaded; False if the server exits or never gets there."""
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc.poll() is not None:
                return False
            try:
                with self.opener.open(self.url("/health"), timeout=5) as r:
                    if r.status == 200:
                        return True
            except (urllib.error.URLError, OSError, ValueError):
                pass
            time.sleep(0.5)
        return False

    def complete(self, prompt, n_predict, temperature, needed):
        """The text after the prompt, or None (the server is gone, or the paragraph needs
        more context than it has)."""
        if needed > self.context or self.gone():
            return None
        body = json.dumps({"prompt": prompt, "n_predict": n_predict, "temperature": temperature,
                           "top_p": 0.95, "stop": ["</target_text>"]}).encode("utf-8")
        request = urllib.request.Request(self.url("/completion"), data=body,
                                         headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=3600) as r:
                return json.loads(r.read().decode("utf-8"))["content"]
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            self.gone()
            return None

    def gone(self):
        """True once the server has exited; says so the first time."""
        if self.proc.poll() is None:
            return False
        if not getattr(self, "said", False):
            self.said = True
            print("WARNING: llama-server stopped; the rest of the tries run llama-completion.\n"
                  + self.tail(), flush=True)
        return True

    def tail(self, lines=6):
        self.log.seek(0)
        return "\n".join(self.log.read().decode("utf-8", "replace").strip().splitlines()[-lines:])

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.log.close()


def start_server(threads, paragraphs, fmt):
    """The run's Server when HUMANIZE_SERVER=1 and llama-server starts, else None. Its
    context fits the longest paragraph of the document."""
    slots = server_slots()
    if not slots:
        return None
    binary = server_binary()
    if not binary:
        print("HUMANIZE_SERVER: llama-server is not next to llama-completion nor on the PATH; "
              "every try runs llama-completion.", flush=True)
        return None
    longest = max((word_count(p, fmt) for p in paragraphs), default=0)
    generated = longest * 3 + 100
    context = context_size(" ".join(["w"] * longest), generated)
    t0 = time.time()
    server = Server(binary, threads, context, slots)
    if not server.ready():
        print("HUMANIZE_SERVER: llama-server did not start; every try runs llama-completion.\n"
              + server.tail(), flush=True)
        server.stop()
        return None
    print(f"Model loaded once in llama-server ({time.time() - t0:.0f} s, context {context}"
          + (f", {slots} tries at once" if slots > 1 else "") + ").", flush=True)
    return server


def _run_llama(prompt_file, paragraph, threads, temperature):
    llama = llama_binary()
    generated = int(len(paragraph.split()) * 3) + 100
    cmd = [llama, "-m", base_model_path(),
           "--lora", adapter_path(),
           *device_args(), "-t", str(threads),
           "-c", str(context_size(paragraph, generated)), "-n", str(generated),
           "--temp", str(temperature), "--top-p", "0.95",
           "-no-cnv", "--no-display-prompt", "-r", "</target_text>", "-f", prompt_file]
    if llama.endswith(".py"):  # a fake llama, for the tests
        cmd = [sys.executable] + cmd
    extra = {}
    if os.name == "nt":  # low priority, like nice on macOS and Linux
        extra["creationflags"] = subprocess.BELOW_NORMAL_PRIORITY_CLASS
    elif shutil.which("nice"):
        cmd = ["nice", "-n", "15"] + cmd
    # llama.cpp writes UTF-8; without an encoding, Windows would read it as cp1252.
    r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, **extra)
    # A failing llama.cpp used to look like a «truncated» try, six times per paragraph. Output
    # with a bad exit code is still used: some builds crash on exit after generating.
    if r.returncode in WRONG_CPU_CODES and not r.stdout.strip():
        raise WrongCPU(wrong_cpu_message(llama, is_built_here()))
    if r.returncode != 0 and not r.stdout.strip():
        tail = "\n".join((r.stderr or "").strip().splitlines()[-6:])
        raise LlamaError(f"llama.cpp exited with code {r.returncode}:\n{tail}")
    return r.stdout


PERCENT_WORDS = check.PERCENT_WORDS


def restore_figure_spelling(original, rewritten):
    """Every figure as the original writes it: «18.4» -> «18,4», «150.000» and «150 mil» ->
    «150 000», «2000» -> «2.000». The value was the same, so the checks passed, and a Spanish
    paper came back with «1,2 MWh» and «0.5 %» in one paragraph."""
    known = {}
    for key, written, _, _ in check.figure_spans(original):
        known.setdefault(key, []).append(written)
    out, last = [], 0
    for key, written, start, end in check.figure_spans(rewritten):
        if key in known and written not in known[key]:
            out += [rewritten[last:start], known[key][0]]
            last = end
    return "".join(out) + rewritten[last:]


def restore_percent_spacing(original, rewritten):
    """«37 %» or «37%», as the original writes them all (Spanish sets a space)."""
    gaps = set(re.findall(r"\d([ \u00a0\u202f]?)%", original))
    if len(gaps) != 1:
        return rewritten
    gap = gaps.pop()
    return re.sub(r"(?<=\d)[ \u00a0\u202f]?%(?![0-9A-Fa-f]{2})", lambda m: gap + "%", rewritten)  # nor «%20»


def restore_ties(original, rewritten, tie):
    """The unbreakable space between a figure and its unit: «500~kW» in LaTeX, a no-break
    space elsewhere. The model writes a plain one, and a line may then end at «500»."""
    for n, unit in set(re.findall(r"(?<![\w.,])(\d[\d.,]*)" + tie + r"([^\W\d_]+)", original)):
        rewritten = re.sub(rf"(?<![\w.,]){re.escape(n)} {re.escape(unit)}(?!\w)",
                           lambda m, n=n, unit=unit: n + tie + unit, rewritten)
    return rewritten


def restore_words(original, rewritten, lang):
    """The original's spelling of words the model writes another way at random: British or
    American, «coste» or «costo»; and the accents that are certain: a name's («Martinez» ->
    «Martínez») and «-ción», which no Spanish word has without it. Other dropped accents
    are check.py's to report: «aumento» may be a word of its own."""
    fixes = {}
    for ours, theirs in check.spelling_changes(original, rewritten):
        if len(theirs) > 6 or not re.search(r"ll?(?:ed|ing)$", theirs):  # «filed» is not «filled»
            fixes[theirs] = ours
    for full, plain in check.accents_dropped(original, rewritten, spanish=lang == "es"):
        name = full[:1].isupper() and re.search(r"(?<![.!?¿¡«\"“:\n] )(?<!^)" + re.escape(full), original)
        if name or (lang == "es" and plain.lower().endswith("cion")):
            fixes[plain.lower()] = full.lower()

    def back(m):
        w = m.group(0)
        new = fixes.get(w.lower())
        return w if new is None else new.upper() if w.isupper() and len(w) > 1 else \
            new[:1].upper() + new[1:] if w[:1].isupper() else new
    return re.sub(r"[^\W\d_]+", back, rewritten) if fixes else rewritten


def written_without_accents(original, rewritten, lang):
    """The «-cion» words of a Spanish try: the model wrote a whole item without accents once
    («resolucion», «generacion», «energia electrica»), and only some can be put back. An
    original written that way itself asks for nothing."""
    if lang != "es" or re.search(r"\w+cion\b", original):
        return []
    return re.findall(r"\w+cion\b", rewritten)


def restore_percent_signs(original, rewritten):
    """The HIP adapter eats the % sign: «60%» comes out as «60». If the original had
    that number with %, it is given back, to the occurrence that is that figure: not to
    «60 percent» (the sign is in words) nor to «the 5 years» when the original also says
    «5 years». Numbers the original did not have with % are left alone."""
    for n in set(re.findall(r"(\d+(?:[.,]\d+)?)\s?%", original)):
        num = rf"(?<![\d.,]){re.escape(n)}"
        if re.search(num + r"\s?%", rewritten):
            continue
        other = {w.lower() for w in re.findall(num + r"\s+(\w+)", original)}
        for m in re.finditer(num + r"(?![\d.,]*\d)(?!\s?%)", rewritten):
            after = rewritten[m.end():]
            if PERCENT_WORDS.match(after):
                break
            word = re.match(r"\s+(\w+)", after)
            if word and word.group(1).lower() in other:
                continue
            rewritten = rewritten[:m.start()] + n + "%" + rewritten[m.end():]
            break
    return rewritten


def restore_currency_signs(original, rewritten):
    """The HIP adapter eats the currency sign as it eats the %: «$150 billion» came back as
    «150 billion» in 6 of 12 logged tries, and the figure was there, so every check passed.
    If the original had that number after a sign, the sign is given back to the first
    occurrence that has none: not to «150 billion dollars» (the currency is in words) nor
    to «the 5 years» when the original also says «5 years»."""
    marks = re.escape(check.CURRENCY)
    for sign, n in sorted(set(re.findall(rf"([{marks}])\s?(\d+(?:[.,]\d+)*)", original))):
        spellings = [n] + ([n.replace(",", "")] if re.fullmatch(r"\d{1,3}(?:,\d{3})+", n) else [])
        nums = "(?:" + "|".join(re.escape(x) for x in spellings) + ")"
        num = rf"(?<![\d.,{marks}])(?<![{marks}]\s){nums}(?![\d.,]*\d)"
        if re.search(rf"{re.escape(sign)}\s?{nums}(?![\d.,]*\d)", rewritten):
            continue
        other = {w.lower() for w in re.findall(num + r"\s+(\w+)", original)}
        for m in re.finditer(num, rewritten):
            after = rewritten[m.end():]
            if check.CURRENCY_WORDS.match(after):
                break
            nxt = re.match(r"\s+(\w+)", after)
            if nxt and nxt.group(1).lower() in other:
                continue
            rewritten = rewritten[:m.start()] + sign + rewritten[m.start():]
            break
    return rewritten


def concepts_in(text, concepts):
    t = check.norm(text)
    return {n for n, variants in concepts if any(check.pattern(v).search(t) for v in variants)}


COPY_RUN = 8  # words in a row that count as copied, not as a shared phrase or a name


def copied_share(original, rewritten, run=COPY_RUN):
    """Share of the rewritten words that sit in runs of `run`+ words copied from the
    original. Calibrated on four essays: HIP's real rewrites copy 0.12-0.45; a paragraph
    it left half untouched, 0.80."""
    a = re.findall(r"\w+", original.lower())
    b = re.findall(r"\w+", rewritten.lower())
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(m.size for m in sm.get_matching_blocks() if m.size >= run) / max(1, len(b))


PARENTHESES = re.compile(r"\(([^()]*)\)")
ROMAN = re.compile(r"c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})", re.I)


def references(text):
    """What is in brackets and looks like a reference: a number, or a roman numeral
    («III», «cap. vi»; a lone «i» only next to a comma, as in «libro i,»). Words made of
    those letters, like «(civil)» or «(I think)», are not numerals."""
    found = []
    for inner in PARENTHESES.findall(text):
        words = re.findall(r"\w+", inner)
        if any(w.isdigit() or (ROMAN.fullmatch(w) and (len(w) > 1 or "," in inner))
               for w in words):
            found.append(inner)
    return found


quotations = check.quotations


def citation_problem(original, rewritten):
    """A quotation of the original that is no longer verbatim, or a reference in
    brackets that brings a number, a numeral or a name the original never had
    («(De Anima, libro i, cap. vi)»). HIP did both on a test essay; a changed quote or an
    invented source is worse than any detector score. A bracket the try only rewords
    («(from 5% to 30% within two years)») is not a new reference."""
    if check.quote_changes(original, rewritten):
        return "(quote changed)"
    words = re.findall(r"\w+", original)
    lower = {w.lower() for w in words}
    for r in references(rewritten):
        for w in re.findall(r"\w+", r):
            numeral = w.isdigit() or (ROMAN.fullmatch(w) and (len(w) > 1 or "," in r))
            if (numeral and w.lower() not in lower) or (
                    not numeral and w[:1].isupper() and len(w) >= 3 and w not in words):
                return "(invented reference)"
    return None


URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"«»“”'’]+")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
INLINE_CODE = re.compile(r"`[^`\n]+`")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def markup_problem(original, rewritten):
    """A URL, link target, e-mail address or `inline code` of the original that is not
    in the try verbatim: a rewritten link or command is broken, whatever a detector says."""
    for pat in (URL, LINK_TARGET, INLINE_CODE, EMAIL):
        for token in pat.findall(original):
            if token.rstrip(".,;:!?") not in rewritten:
                return "(link or code changed)"
    return None


STRAY = "$\\{}#*_|~^<>@"


def symbols_added(original, rewritten):
    """Markup characters the try has more of than the original («$», «\\», «{»…): the
    model sometimes wraps a figure in «$…$» or starts a list. A one-character fix each."""
    return [c for c in STRAY if rewritten.count(c) > original.count(c)]


numbers_lost = check.numbers_lost  # a try that drops a year or an amount is retried
numbers_added = check.numbers_added  # a try that invents one is never used


# Problems that still leave a usable try, best first: if every try has one, the best is
# kept and a warning says what to look at. Any other problem means the try is not used.
SOFT = ("(accents dropped)", "(symbols added)", "(AI tells)", "(limit changed)", "(number changed)",
        "(copied)")
# a try that lost, repeated or renumbered a placeholder
PIECES = ("(term lost or repeated)", "(citation or formula lost or repeated)",
          "(Word formatting changed)", "(LaTeX changed)")
FALLBACK_STATUS = {"(AI tells)": "fewest tells of", "(number changed)": "a figure to put back, best of",
                   "(copied)": "least copied of", "(limit changed)": "a limit to put back, best of",
                   "(accents dropped)": "accents to put back, best of", "(symbols added)": "stray symbols to remove, best of"}


def acceptable(p, r, wanted, concepts, max_copied, max_tells=None, lang="en"):
    """(problem, copied share) for one try: problem is None when the try can be used.
    With max_tells, a try that scores more than that in tells.py is «(AI tells)»."""
    if len(r.split()) < 0.6 * len(p.split()) or len(r.split()) > 1.6 * len(p.split()) + 10:
        return "(truncated or too long)", 0.0
    missing = wanted - concepts_in(r, concepts)
    if missing:
        return sorted(missing)[0], 0.0
    problem = citation_problem(p, r) or markup_problem(p, r)
    if problem:
        return problem, 0.0
    if numbers_added(p, r):
        return "(figure added)", 0.0
    if check.bounds_flipped(p, r):
        return "(limit turned round)", 0.0
    if check.result_changes(p, r, [v for _, vs in concepts for v in vs]):
        return "(result changed)", 0.0
    share = copied_share(p, r)
    if share > max_copied:
        return "(copied)", share
    if numbers_lost(p, r) or check.percent_lost(p, r) or check.spread_lost(p, r):
        return "(number changed)", share
    if check.limits_lost(p, r):
        return "(limit changed)", share
    if max_tells is not None and tells.score(r, lang) > max_tells:
        return "(AI tells)", share
    if symbols_added(p, r):
        return "(symbols added)", share
    return None, share


is_title = tells.is_title


def title_block(p, fmt="text"):
    """A heading-like line («Fast setup», a Word paragraph of a few words): kept as it is."""
    return is_title(blocks.prose_of(p, fmt) if fmt == "docx" else p)


def short_item(text):
    """A list item too short to rewrite («Fast setup»). Longer bullets are rewritten even
    without a final period: most AI bullets are fragments of 6 to 12 words."""
    return len(text.split()) <= 5


def main():
    ap = argparse.ArgumentParser(description="Rewrite with a local base model (HIP), paragraph by paragraph.")
    ap.add_argument("original")
    ap.add_argument("-o", "--output", "--salida", dest="output", required=True)
    ap.add_argument("--concepts", "--conceptos", dest="concepts",
                    help="file of concepts that must not be lost")
    ap.add_argument("--tries", "--intentos", dest="tries", type=int, default=6,
                    help="tries per paragraph (6); only a paragraph that fails uses more than one")
    ap.add_argument("--max-copied", dest="max_copied", type=float, default=0.6,
                    help="retry a try that copies more than this share of the original (0.6)")
    ap.add_argument("--threads", "--hilos", dest="threads", type=int, default=4,
                    help="CPU threads (4)")
    ap.add_argument("--only", help="redo only these paragraphs (e.g. 7,11) of an existing output, "
                    "from the original, keeping the others and their hand fixes")
    ap.add_argument("--lead", help="opening words for the rewritten paragraphs instead of the "
                    "original's first two (e.g. \"Desde la\"); use it with --only")
    ap.add_argument("--part", type=int, metavar="K",
                    help="with --only N: redo only part K of a paragraph that was rewritten in "
                         "parts, keeping the other parts and their hand fixes")
    ap.add_argument("--resume", action="store_true",
                    help="continue an interrupted run: keep every paragraph already rewritten in "
                         "the output and redo only those still as in the original")
    ap.add_argument("--protect-terms", dest="protect_terms", action="store_true",
                    help="give the model the concepts of --concepts as fixed placeholders, so it "
                         "writes around them and cannot drop or garble them (not measured yet)")
    ap.add_argument("--max-words", dest="max_words", type=int, default=0, metavar="N",
                    help="rewrite a paragraph longer than N words in runs of whole sentences "
                         "and put it back as one paragraph (for a long abstract that keeps "
                         "losing terms; try 100)")
    ap.add_argument("--temperature", type=float, default=1.0,
                    help="sampling temperature (1.0); 1.1-1.2 gives more varied candidates")
    ap.add_argument("--candidates", type=int, metavar="N",
                    help="with --only: write N acceptable versions of each paragraph to "
                    "<output>.candidates/ instead of changing the output")
    ap.add_argument("--take", metavar="N=FILE",
                    help="put the text of FILE in paragraph N of the output (no model needed)")
    ap.add_argument("--max-tells", dest="max_tells", type=int, metavar="N",
                    help="retry a try that scores more than N in scripts/tells.py; if every try "
                    "does, the one with the fewest tells is kept")
    args = ap.parse_args()

    if args.take:
        return take(args.original, args.output, args.take)
    for flag, value in (("--candidates", args.candidates), ("--lead", args.lead)):
        if value and not args.only:
            print(f"ERROR: {flag} needs --only (which paragraphs)", file=sys.stderr)
            return 2
    if args.tries < 1:
        print("ERROR: --tries must be 1 or more", file=sys.stderr)
        return 2

    if not llama_binary():
        print("ERROR: llama.cpp is missing. " + HOW_TO_INSTALL_LLAMA, file=sys.stderr)
        return 2
    for path in (base_model_path(), adapter_path()):
        if not os.path.isfile(path):
            print(f"ERROR: {path} is missing; run scripts/install_model.py", file=sys.stderr)
            return 2

    text = blocks.read(args.original)
    concepts = check.load_concepts(args.concepts) if args.concepts else []
    args.fmt = blocks.format_of(args.original)
    args.template = args.original  # a Word output is rebuilt from this file's zip
    # an acronym's long form («large language model (LLM)») is a concept too
    concepts = check.with_definitions(concepts, blocks.plain(text, args.fmt))
    if args.fmt == "docx":
        kept_word = word.kept_counts(text)
        if kept_word:
            print("Left as they are in the Word file: " + ", ".join(
                f"{n} paragraphs with {why}" for why, n in kept_word.items())
                + ". Accept the tracked changes and resolve the comments first to have them rewritten.")
    frame, paragraphs = blocks.parse(text, args.fmt)
    if args.fmt == "docx":
        heavy = [(i, n / w) for i, (n, w) in enumerate(map(word.locked_share, paragraphs), 1)
                 if n >= 8 and n >= 0.25 * w]
        if heavy:
            print("In the Word file, these paragraphs have a quarter or more of their words in "
                  "a formatting of their own (bold, italics, a size or colour set by hand), "
                  "which stay as they are: " + ", ".join(f"{i} ({share:.0%})" for i, share in heavy)
                  + ". If it is not meant, clear the direct formatting in Word (Ctrl+Space) first.")
    lang = join.detect_language(" ".join(blocks.prose_of(b, args.fmt) for b in paragraphs))
    kept, kept_frame, only = None, None, None
    if args.resume and os.path.isfile(args.output) and not args.only:
        done = blocks.parse(blocks.read(args.output), args.fmt)[1]
        if len(done) == len(paragraphs):
            todo = [i for i, (a, b) in enumerate(zip(paragraphs, done), 1)
                    if a == b and blocks.kind(a, args.fmt) in blocks.PROSE
                    and not title_block(a, args.fmt)]
            print(f"Resuming: {len(paragraphs) - len(todo)} paragraphs kept, {len(todo)} to do")
            if not todo:
                return 0
            args.only = ",".join(map(str, todo))
    if args.part is not None and (not args.only or "," in args.only):
        print("ERROR: --part K needs --only with one paragraph, like --only 1 --part 3",
              file=sys.stderr)
        return 2
    if args.only:
        only = parse_only(args.only, len(paragraphs))
        if only is None:
            return 2
        if not os.path.isfile(args.output):
            print(f"ERROR: --only needs the existing {args.output}", file=sys.stderr)
            return 2
        kept_frame, kept = blocks.parse(blocks.read(args.output), args.fmt)
        args.template = args.output  # keep what was changed in it since, other parts included
        if len(kept) != len(paragraphs):
            print(f"ERROR: {args.output} has {len(kept)} paragraphs and the original "
                  f"{len(paragraphs)}; --only needs the same count", file=sys.stderr)
            return 2
    global SERVER
    SERVER = start_server(args.threads, paragraphs, args.fmt)
    try:
        return run_paragraphs(args, kept_frame or frame, paragraphs, kept, only, concepts, lang)
    except LlamaError as e:
        print(f"ERROR: {e}\nThe paragraphs finished before it are saved in {args.output}."
              + ("" if isinstance(e, WrongCPU)  # it says what to do
                 else " Check that llama.cpp runs: " + HOW_TO_INSTALL_LLAMA), file=sys.stderr)
        return 2
    finally:
        if SERVER is not None:
            SERVER.stop()
            SERVER = None


def parse_only(spec, count):
    """{paragraph numbers} from «7,11», or None after printing why it is wrong."""
    try:
        only = {int(n) for n in spec.split(",") if n.strip()}
    except ValueError:
        print(f"ERROR: --only takes paragraph numbers separated by commas, like 7,11; got {spec}",
              file=sys.stderr)
        return None
    wrong = sorted(n for n in only if not 1 <= n <= count)
    if wrong or not only:
        print(f"ERROR: --only {spec}: the original has {count} paragraphs (1 to {count})",
              file=sys.stderr)
        return None
    return only


# Citations and math of a text or Markdown manuscript reach the model as placeholders, as
# \cite and $…$ do in LaTeX, where they held in every try of a real run: «(Smith et al.,
# 2020; Lee, 2019)», «[12]», «[3–5, 9]», a footnote «[^2]», the «(2020)» of a narrative
# «Smith (2020)», and inline math «$r_t = p_t q_t$» (pandoc's rule: no space inside the
# dollars, no digit after the closing one, so «$5 and $10» is money) or «\(x\)».
# A numbered cluster («[12], [14]–[16]») is one piece: alone, its dash came back as «--».
# A narrative citation («Wang (2021) reports») is not a piece: it is part of the sentence,
# and a lone «(2021)» lost its author («… are noisy (2021)»), a locked «Wang (2021)» its
# grammar («… are noisy [3]»). Its authors are concepts instead (check.cited_authors).
NUMBERED = r"\[\d+(?:\s*[,;–-]\s*\d+)*\]"
# So does a statistic in brackets, «(t(29) = 14.6, p < 0.001, 95% CI [898, 1190])», «(n = 30)»,
# and an interval «[0.12, 0.34]»: as words, a real try wrote «(t = (29) = 14.6, …».
STATISTIC = (r"\((?=(?:[^()]|\([^()]*\))*?[=<>≤≥]\s*[-−$€£¥]?\d)(?:[^()]|\([^()]*\)){3,250}\)"
             r"|\[\s*[-−$€£¥]?\d[\d.,]*%?\s*[,;]\s*[-−$€£¥]?\d[\d.,]*%?\s*\]")
CITATION = re.compile(
    STATISTIC +
    r"|\[\^[^\]\s]+\]"
    r"|" + NUMBERED + r"(?:\s*[,;–-]\s*" + NUMBERED + r")*"
    r"|" + check.PARENTHETICAL +
    r"|(?<![\w$\\])\$(?=\S)[^$\n]{1,200}?(?<=\S)\$(?!\d)"
    r"|\\\(.{1,200}?\\\)")


def protect_citations(text):
    """(text with each citation and inline formula as «[n]», {n: what it stands for})."""
    pieces, out, last = {}, [], 0
    for m in CITATION.finditer(text):
        pieces[len(pieces) + 1] = m.group(0)
        out += [text[last:m.start()], f"[{len(pieces)}]"]
        last = m.end()
    return "".join(out) + text[last:], pieces


def protect_terms(text, concepts):
    """(text with each concept of concepts.txt as «[n]», {n: the words it stands for}).
    With --protect-terms the model writes around the terms instead of rewording them: a run
    lost or garbled a term of art («cross-entropy method», «off-window») in every try.
    Only terms of more than one word, hyphenated or with a digit («cross-entropy method»,
    «off-window», «Claude Sonnet 5.5»): hiding every concept leaves the model a sentence of
    brackets. Numbers follow any placeholder already in the text; overlapping matches keep
    the longest; a concept with «*» takes the rest of the word."""
    chars, where = [], []
    for i, c in enumerate(text):
        for d in check.norm(c):
            chars.append(d)
            where.append(i)
    low = "".join(chars)
    spans = []
    for _, variants in concepts:
        for v in variants:
            if not re.search(r"[\s\-\d]", v.strip().rstrip("*")):
                continue  # one plain word («frozen») stays readable; terms of art are locked
            for m in check.pattern(v).finditer(low):
                a, b = m.start(), m.end()
                if v.rstrip().endswith("*"):
                    while b < len(low) and (low[b].isalnum() or low[b] == "-"):
                        b += 1
                spans.append((where[a], where[b - 1] + 1))
    taken = [(m.start(), m.end()) for m in latex.PLACEHOLDER.finditer(text)]
    chosen = []
    for a, b in sorted(set(spans), key=lambda x: (-(x[1] - x[0]), x[0])):
        if all(b <= c or a >= d for c, d in chosen + taken):
            chosen.append((a, b))
    n = max((int(x) for x in latex.PLACEHOLDER.findall(text)), default=0)
    terms, out, last = {}, [], 0
    for a, b in sorted(chosen):
        n += 1
        terms[n] = text[a:b]
        out += [text[last:a], f"[{n}]"]
        last = b
    return "".join(out) + text[last:], terms


YEAR_IN_SQUARE = re.compile(r"\[(" + check.YEAR + r"(?:[,;]\s*(?:pp?\.\s*)?\d+(?:[–-]\d+)?)?)\]")
YEAR_IN_ROUND = re.compile(r"\((" + check.YEAR + r"(?:[,;]\s*(?:pp?\.\s*)?\d+(?:[–-]\d+)?)?)\)")


def repair_brackets(shown, r):
    """Two habits of HIP around placeholders, put right before any check: placeholders
    written in round brackets (a real try wrote «(1)»… «(4)» for «[1]»… «[4]»), and a
    cited year put in square ones («Wang [2021]», «Kim [2020, p.4]» for «(2020, p. 4)»).
    A «(3)» the text already had is left alone."""
    for k in {int(n) for n in latex.PLACEHOLDER.findall(shown)}:
        if f"[{k}]" not in r and r.count(f"({k})") == 1 and f"({k})" not in shown:
            r = r.replace(f"({k})", f"[{k}]")
    years = {re.sub(r"\s+", "", m.group(1)): m.group(0) for m in YEAR_IN_ROUND.finditer(shown)}
    return YEAR_IN_SQUARE.sub(lambda m: years.get(re.sub(r"\s+", "", m.group(1)), m.group(0)), r)


def drop_repeated_citations(r, cites):
    """A citation written after each half of a sentence («… 37% [1] and prices rose 18.4%
    [1]»), where the original has it once at the end: only the last is kept, as the original
    had it. 3 of 6 tries of a real LaTeX paragraph were refused for that alone. Not across
    two sentences: the first would lose its source, and the try is refused as before."""
    for k in cites:
        mark = f"[{k}]"
        while r.count(mark) > 1:
            a = r.find(mark)
            b = r.find(mark, a + 1)
            between = r[a + len(mark):b]
            if latex.PLACEHOLDER.search(between) or re.search(r"[.!?]\s+[^\sa-z]", between):
                break
            r = r[:a].rstrip(" ") + r[a + len(mark):]
    return r


def is_citation(piece):
    """Whether a placeholder stands for a citation and not for math, a term or a command."""
    return bool(re.match(r"~?\\(?:[a-zA-Z]*cite|cite)[a-zA-Z]*\*?[\[{]|\[\d|\((?!\\)", piece or ""))


def citation_numbers(pieces, cites):
    """The placeholders of a try that stand for citations. In Word a bold word reaches the
    model as «[2]» too, and protect_citations() sees that as a numbered citation: dropping
    one of those would drop a word."""
    pieces = pieces or {}
    inner = {f"[{k}]": x for k, x in pieces.items()}  # what «[2]» stands for, seen twice
    return [k for k, x in (cites or pieces).items() if is_citation(inner.get(x, x))]


def acronyms_defined_again(p, r):
    """«a joint Markov decision process (MDP) model» -> «a joint MDP model», where this
    paragraph of the original says only «MDP»: a paper defines an acronym once, and the
    model spelled it out again in a list item of two real runs."""
    here = {acr for _, acr in check.definitions(p)}
    for long_form, acr in check.definitions(r):
        if acr in here or not re.search(rf"(?<!\w){re.escape(acr)}s?(?!\w)", p):
            continue

        def short(m):
            article = m.group(1) or ""
            if article.strip().lower() in ("a", "an"):
                ours = re.search(rf"\b([Aa]n?)\s+{re.escape(acr)}", p)
                word = ours.group(1).lower() if ours else "an" if acr[0] in "AEFHILMNORSX" else "a"
                article = (word.capitalize() if article[0].isupper() else word) + " "
            return article + acr + m.group(2)
        r = re.sub(rf"(\b[Aa]n?\s+)?{re.escape(long_form)}\s+\({re.escape(acr)}(s?)\)", short, r)
    return r


def restore_terms(r, terms):
    """The try with its terms back, or None if one is missing or repeated. In one pass:
    «[2] … [1]» of the original are pieces 1 and 2, and putting «[2]» back for 1 before
    replacing 2 would swap the citations."""
    for k in terms:
        if len(re.findall(r"\[%d\]" % k, r)) != 1:
            return None
    return re.sub(r"\[(\d+)\]", lambda m: terms.get(int(m.group(1)), m.group(0)), r)


def one_try(p, args, concepts, lang, lead=None):
    """(problem, copied share, text, (plain p, plain try)) for one model call on paragraph
    or item p. In LaTeX the model sees the prose with placeholders; a try that breaks one
    is «(LaTeX changed)», and the text returned is the try put back in LaTeX. The checks
    read the plain prose, so a placeholder's number is not taken for a figure."""
    fmt = getattr(args, "fmt", "text")
    if fmt == "latex":
        visible, pieces = latex.protect(p)
        plain_p = latex.strip_placeholders(visible)
    elif fmt == "docx":
        visible, pieces = word.protect(p)
        plain_p = word.strip_placeholders(visible)
    elif fmt == "marked":  # a run of a long Word paragraph: its placeholders are fixed
        visible, plain_p = p, word.strip_placeholders(p)
        pieces = {int(n): None for n in word.PLACEHOLDER.findall(p)}
    else:
        visible, pieces, plain_p = p, None, p
    terms, cites = {}, {}
    shown = visible
    # in LaTeX, \cite and math are placeholders already, but not a statistic typed as text
    if fmt != "latex" or re.search(STATISTIC, visible):
        shown, cites = protect_citations(visible)
    if getattr(args, "protect_terms", False) and concepts:
        shown, terms = protect_terms(shown, concepts)
    r = repair_brackets(shown, rewrite_paragraph(shown, args.threads, args.temperature, lead, lang))
    if fmt != "latex" and "\\%" not in shown:
        r = r.replace("\\%", "%")  # HIP writes LaTeX's «\%» for a plain «%» now and then
    if fmt != "latex" and "\\$" not in shown:  # «$\$0.09$», «$\$$0.10», «\$0.09» for a plain «$0.09»
        r = re.sub(r"\$?\\\$\$?(\d[\d.,]*\d|\d)\$?(?!\d)", r"$\1", r)
    if fmt != "latex" and "$" not in shown:  # and «$B=3$» for a plain «B = 3»
        r = re.sub(r"\$([^$\n]{1,60})\$", r"\1", r)
    r = drop_repeated_citations(r, citation_numbers(pieces, cites))
    # A try that breaks a placeholder is refused with what the model wrote, [n] and all, for
    # the refused sheet: of 12 logged tries one cited «[1]» after each half of a sentence it
    # had split, and one renumbered them «[1] [2] [3] [3]».
    raw = (shown, r)
    if terms:
        r = restore_terms(r, terms)
        if r is None:
            return "(term lost or repeated)", 0.0, None, raw
    if cites:
        r = restore_terms(r, cites)
        if r is None:
            return "(citation or formula lost or repeated)", 0.0, None, raw
    unaccented = written_without_accents(visible, r, lang)
    r = acronyms_defined_again(visible, r)
    if "±" in visible:  # the model may write it on a keyboard's keys
        r = re.sub(r"(?<=[\d%])\s*\+\s?/?\s?[-−–]\s*(?=[$€£¥]?\d)", " ± ", r)
    r = restore_words(visible, restore_figure_spelling(visible, r), lang)
    r = restore_percent_spacing(visible, restore_percent_signs(visible, r))
    r = restore_currency_signs(visible, r)  # in LaTeX too: «\$150» reaches the model as «$150»
    if fmt != "latex":
        r = restore_ties(visible, r, "\u00a0")
    if pieces is None:
        text, plain_r = r, r
    elif fmt == "marked":
        if word.problem(visible, r, pieces):
            return "(Word formatting changed)", 0.0, None, raw
        text, plain_r = r, word.strip_placeholders(r)
    elif fmt == "docx":
        text = None if word.problem(visible, r, pieces) else word.restore(r, pieces)
        if text is None:
            return "(Word formatting changed)", 0.0, None, raw
        plain_r = word.strip_placeholders(r)
    else:
        text = None if latex.problem(visible, r, pieces) else latex.restore(r, pieces)
        if text is None:
            return "(LaTeX changed)", 0.0, None, raw
        text = restore_ties(p, text, "~")
        plain_r = latex.strip_placeholders(r)
    problem, share = acceptable(plain_p, plain_r, concepts_in(plain_p, concepts), concepts,
                                args.max_copied, args.max_tells, lang)
    if problem is None and unaccented:
        problem = "(accents dropped)"
    return problem, share, text, (plain_p, plain_r)


class Lost(collections.Counter):
    """The problems of the refused tries of one paragraph or item, with what each try
    wrote: when every try is refused, the user can see whether the model lost a concept or
    put a faithful synonym for an ordinary word («framework» -> «approach» in a real run)."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.tries = []


def refusal(problem, plain, concepts, args, lang):
    """(problem, what the try wrote, every concept it lost, what else was wrong with it)
    for a refused try. The problem names one lost concept, the first in the alphabet: a real
    try reported as «decision-making» had also lost «effectiveness» and «expect*». What else
    was wrong is None when the lost concepts were all that stood between the try and the
    text: those are the concepts to look at in the concepts file."""
    if not plain:
        return problem, None, [], None
    pp, pr = plain
    if problem == "(result changed)":  # say which: the figures are all there
        what = check.result_changes(pp, pr, [v for _, vs in concepts for v in vs])
        return f"(result changed: {'; '.join(what)})", pr, [], None
    if problem.startswith("("):  # cut short, a figure added…: what it lost follows from that
        return problem, pr, [], None
    wanted, kept = concepts_in(pp, concepts), concepts_in(pr, concepts)
    missing = sorted(wanted - kept)
    rest = None
    if missing:
        rest = acceptable(pp, pr, wanted & kept, concepts, args.max_copied,
                          getattr(args, "max_tells", None), lang)[0]
    return problem, pr, missing, rest


def only_problem(tries):
    """{concept: tries in which losing it was the only thing wrong}."""
    return collections.Counter(missing[0] for _, _, missing, rest in tries
                               if len(missing) == 1 and rest is None)


def faithful(plain, lang):
    """How a try that passed compares with another, best first: the flags the review sheet
    would raise, then AI tells, then how much longer it came out."""
    pp, pr = plain
    return len(meaning_flags(pp, pr)), tells.score(pr, lang), abs(len(pr.split()) - len(pp.split()))


def rewrite_unit(p, args, concepts, lang, lead=None):
    """One paragraph or list item through its tries: (text, tries used, fallback, lost).
    fallback is the soft problem of a kept try that was not clean (None if it was);
    lost counts the problems of the tries when the original had to be kept. --lead is
    for paragraphs: every item of a list opening with the same words would be a tell."""
    soft, lost, n = [], Lost(), 0
    while n < args.tries:
        batch = min(at_once(), args.tries - n)
        good = []
        for problem, share, text, plain in together(lambda: one_try(p, args, concepts, lang, lead), batch):
            n += 1
            if problem is None:
                good.append((faithful(plain, lang) if batch > 1 else (), n, text))
            elif problem in SOFT:
                pp, pr = plain
                metric = (tells.score(pr, lang) if problem == "(AI tells)" else
                          len(numbers_lost(pp, pr)) if problem == "(number changed)" else
                          len(symbols_added(pp, pr)) if problem == "(symbols added)" else
                          len(check.limits_lost(pp, pr)) if problem == "(limit changed)" else share)
                soft.append((SOFT.index(problem), metric, text, problem))
            else:
                lost[problem] += 1
                lost.tries.append(refusal(problem, plain, concepts, args, lang))
        if good:  # several written at once: the one with the fewest flags
            return min(good, key=lambda g: g[:2])[2], n, None, lost
    if soft:
        _, _, r, problem = min(soft, key=lambda c: (c[0], c[1]))
        return r, args.tries, problem, lost
    return p, args.tries, None, lost


def note(report, label, p, text, fallback, lost, lang, fmt="text"):
    """Adds what the user has to look at for one paragraph or item to the report."""
    if fallback and fmt == "latex":
        p, text = latex.plain(p), latex.plain(text)
    elif fmt == "docx":
        p, text = word.text_of(p), word.text_of(text)
    elif fmt == "marked":
        p, text = word.strip_placeholders(p), word.strip_placeholders(text)
    if fallback == "(copied)":
        report["copied"].append(f"{label} ({copied_share(p, text):.0%})")
    elif fallback == "(AI tells)":
        report["tells"].append(f"{label} (score {tells.score(text, lang)})")
    elif fallback == "(number changed)":
        gone = numbers_lost(p, text) + check.percent_lost(p, text) + check.spread_lost(p, text)
        report["numbers"].append(f"{label} ({', '.join(gone)})")
    elif fallback == "(limit changed)":
        report["limits"].append(f"{label} ({'; '.join(check.limits_lost(p, text))})")
    elif fallback == "(accents dropped)":
        report["accents"].append(label)
    elif fallback == "(symbols added)":
        report["symbols"].append(f"{label} ({' '.join(symbols_added(p, text))})")
    elif text == p:
        why = ", ".join(c for c, _ in lost.most_common(2)) or "the model gave it back unchanged"
        report["untouched"].append(f"{label} ({why})")
        if getattr(lost, "tries", None):
            original = latex.plain(p) if fmt == "latex" else p
            report.setdefault("refused", []).append((label, original, lost.tries))


def write_refused(path, output, refused):
    """What the model wrote in each refused try of the paragraphs kept as the original."""
    lines = [f"# Refused tries: {os.path.basename(output)}", "",
             "Every try of these was refused, so the original was kept. Read what the model "
             "wrote: a concept it replaced with a faithful synonym («framework» -> «approach») "
             "is too strict for the concepts file (add the synonym with | or drop the word); "
             "one it really lost is the guard doing its job. Never paste a refused try in: "
             "redo the paragraph with --only (and --part).", ""]
    if output.endswith((".tex", ".docx")):
        lines += ["A try that kept its citations, formulas and formatting is shown without them.", ""]
    for label, original, tries in refused:
        lines += [f"## {label}", ""]
        often = collections.Counter(c for _, _, missing, _ in tries for c in missing)
        alone = only_problem(tries)
        if often:
            lines += ["Lost: " + ", ".join(
                f"`{c}` in {k} of {len(tries)} tries"
                + (f" (the only thing wrong in {alone[c]})" if alone[c] else "")
                for c, k in often.most_common()) + ".", ""]
        if any(problem in PIECES for problem, _, _, _ in tries):
            lines += ["In a try refused for its pieces, [n] stands for a citation, a formula, a "
                      "term or a formatted word, as the model saw it: one that is missing, "
                      "repeated or renumbered is why.", ""]
        lines.append(f"- **original:** {original}")
        for n, (problem, text, missing, rest) in enumerate(tries, 1):
            if missing:
                why = ("(lost " + ", ".join(f"`{c}`" for c in missing)
                       + ("; nothing else wrong" if rest is None else f"; also {rest}"
                          if rest.startswith("(") else "") + ")")
            else:
                why = problem if problem.startswith("(") else f"(lost `{problem}`)"
            lines.append(f"- **try {n}, refused {why}:** {text or '(nothing to show)'}")
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9ÁÉÍÓÚÑ¿¡«\"“(\\])")


AUTO_PARTS, AUTO_PARTS_WORDS = 150, 100  # a paragraph this long that fails is redone in parts
AUTO_WHOLE_TRIES = 2  # a real 294-word abstract failed 6 of 6 whole tries: 10 minutes lost


def word_count(p, fmt):
    """Words of a paragraph as the model reads them (a Word paragraph's prose, not its XML)."""
    return len((word.prose_of(p) if fmt == "docx" else p).split())


def parts(p, fmt, max_words):
    """A long paragraph in runs of whole sentences of up to max_words words each (a longer
    sentence is a run alone), to be rewritten one by one and put back as ONE paragraph: the
    model loses terms on long paragraphs, and an abstract must stay a single paragraph.
    [p] when it is short, or a LaTeX paragraph with a comment (a line end matters there).
    A Word paragraph's runs are its prose with the placeholders in them; join_parts puts
    the formatting back."""
    if fmt == "marked" or not max_words or word_count(p, fmt) <= max_words:
        return [p]
    if fmt == "docx":
        p, fmt = word.protect(p)[0], "text"
    if fmt == "latex":
        if re.search(r"(?<!\\)%", p):
            return [p]
        sentences = latex.sentence_lines(re.sub(r"\s*\n\s*", " ", p.strip())).split("\n")
    else:
        sentences = []
        for s in SENTENCE_END.split(" ".join(p.split())):
            if sentences and join.no_period_end(sentences[-1]):
                sentences[-1] += " " + s  # «et al. Smith», «Fig. 3»: not a sentence end
            else:
                sentences.append(s)
    runs = []
    for s in sentences:
        if runs and len(runs[-1].split()) + len(s.split()) <= max_words:
            runs[-1] += " " + s
        else:
            runs.append(s)
    return runs


def unit_args(args):
    """The arguments for the runs of a paragraph: for Word, runs of prose with fixed
    placeholders («marked»), not paragraphs of XML."""
    if getattr(args, "fmt", "text") != "docx":
        return args
    sub = copy.copy(args)
    sub.fmt = "marked"
    return sub


def join_parts(texts, p, fmt):
    """The rewritten runs of paragraph p as one paragraph again; in Word, with the
    paragraph's formatting and every piece back where its placeholder is."""
    if fmt == "docx":
        return word.restore(" ".join(texts), word.protect(p)[1])
    return ("\n" if fmt == "latex" else " ").join(texts)


def rewrite_block(i, p, args, concepts, lang, report):
    """(rewritten block, status) for block i. Code, tables, headings, quotations and
    titles stay; a list is rewritten item by item and keeps its markers."""
    fmt = getattr(args, "fmt", "text")
    k = blocks.kind(p, fmt)
    if k not in blocks.PROSE or (k == "prose" and title_block(p, fmt)):
        return p, f"kept ({'title' if k == 'prose' else k})"
    if k == "list":
        pairs, done, count = [], 0, 0
        for j, (marker, item) in enumerate(blocks.items(p, fmt), 1):
            count += bool(item)
            if short_item(item):
                pairs.append((marker, item))
                continue
            text, _, fallback, lost = rewrite_unit(item, args, concepts, lang)
            note(report, f"{i}.{j}", item, text, fallback, lost, lang, fmt)
            done += text != item
            pairs.append((marker, text))
        return blocks.rebuild(pairs, fmt), f"list, {done} of {count} items rewritten"
    runs = parts(p, fmt, getattr(args, "max_words", 0))
    long_ = word_count(p, fmt) > AUTO_PARTS
    if len(runs) == 1:
        whole = args
        if long_:  # a long paragraph gets fewer whole tries, then parts
            whole = copy.copy(args)
            whole.tries = min(args.tries, max(AUTO_WHOLE_TRIES, at_once()))
        text, n, fallback, lost = rewrite_unit(p, whole, concepts, lang, args.lead)
        if text == p and long_:  # a long paragraph kept losing terms
            runs = parts(p, fmt, AUTO_PARTS_WORDS)
            if len(runs) > 1:
                print(f"  paragraph {i}: left as the original in {n} tries; "
                      f"rewriting it in {len(runs)} parts", flush=True)
    if len(runs) > 1:
        out, unit = [], unit_args(args)
        for j, run in enumerate(runs, 1):
            text, _, fallback, lost = rewrite_unit(run, unit, concepts, lang,
                                                   args.lead if j == 1 else None)
            note(report, f"{i} (part {j})", run, text, fallback, lost, lang,
                 getattr(unit, "fmt", "text"))
            out.append(text)
        done = sum(t != r for t, r in zip(out, runs))
        report.setdefault("parts", {})[str(i)] = {"source": runs, "text": out}
        for j, run in enumerate(runs, 1):
            print(f"  paragraph {i}, part {j}: «{' '.join(run.split()[:7])}…»"
                  + ("" if out[j - 1] != run else " (kept as the original)"), flush=True)
        return join_parts(out, p, fmt), f"one paragraph in {len(runs)} parts, {done} rewritten"
    note(report, str(i), p, text, fallback, lost, lang, fmt)
    status = ("unchanged" if text == p else f"done, {FALLBACK_STATUS[fallback]} {n} tries"
              if fallback else "done" if n == 1 else f"done, the most faithful of {n} tries"
              if at_once() > 1 else f"done, try {n}")
    return text, status


def part_to_redo(i, p, current, entry, args):
    """(source run, its text now) of part --part of paragraph i, or None after saying why.
    p is the original paragraph, which a Word paragraph's parts are put back into."""
    k = args.part
    if not entry:
        print(f"ERROR: paragraph {i} was not rewritten in parts (nothing in "
              f"{args.output}.parts.json); redo the whole paragraph with --only {i}",
              file=sys.stderr)
        return None
    if not 1 <= k <= len(entry["source"]):
        print(f"ERROR: paragraph {i} has parts 1 to {len(entry['source'])}", file=sys.stderr)
        return None
    old = entry["text"][k - 1]
    if getattr(args, "fmt", "text") == "docx":
        # Word's text is spread over runs: the paragraph must read as its parts do
        if word.text_of(join_parts(entry["text"], p, "docx")) != word.text_of(current):
            print(f"ERROR: paragraph {i} was changed since its parts were written (a fix made "
                  f"outside fix.py?); redo the whole paragraph with --only {i}", file=sys.stderr)
            return None
    elif old not in current:
        print(f"ERROR: part {k} of paragraph {i} was changed by hand since it was written; "
              "undo that fix (it is being redone anyway) and run it again", file=sys.stderr)
        return None
    return entry["source"][k - 1], old


def with_part(current, p, entry, k, text, fmt):
    """Paragraph `current` with the text of its part k replaced by `text`."""
    if fmt == "docx":
        texts = list(entry["text"])
        texts[k - 1] = text
        return join_parts(texts, p, fmt)
    return current.replace(entry["text"][k - 1], text, 1)


def write_part_candidates(i, p, current, entry, args, concepts, lang):
    """Up to N versions of one part, each saved as the whole paragraph with only that part
    replaced, so they are measured in context and adopted with --take like any other."""
    got = part_to_redo(i, p, current, entry, args)
    if got is None:
        return False
    run, _ = got
    k, fmt, unit = args.part, getattr(args, "fmt", "text"), unit_args(args)
    folder = args.output + ".candidates"
    os.makedirs(folder, exist_ok=True)
    found, tally, written = 0, [0], []
    for cand in itertools.islice(candidates_of(run, unit, concepts, lang, tally), args.candidates):
        found += 1
        text = cand[0]
        whole = with_part(current, p, entry, k, text, fmt)
        path = os.path.join(folder, f"p{i:02d}-part{k}-{found}" + (".xml" if fmt == "docx" else ".txt"))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(whole + "\n")
        if fmt == "docx":  # the paragraph's XML is for --take; this is for reading and measuring
            with open(path[:-4] + ".txt", "w", encoding="utf-8") as fh:
                fh.write(word.text_of(whole) + "\n")
        with open(path + ".part.json", "w", encoding="utf-8") as fh:
            json.dump({"paragraph": i, "part": k, "text": text}, fh, ensure_ascii=False)
        hits = tells.find(word.strip_placeholders(text) if fmt == "docx" else text, lang)
        flags = meaning_flags(run, text, getattr(unit, "fmt", "text"))
        words, grown = length(run, text, getattr(unit, "fmt", "text"))
        written.append((len(flags), sum(w for _, w, _ in hits), words, path))
        print(f"Paragraph {i}, part {k}: {path} (tells {written[-1][1]}, {grown}"
              + (f"; flags: {'; '.join(flags)}" if flags else "") + f"): {text}", flush=True)
    if found < args.candidates:
        print(f"Paragraph {i}, part {k}: only {found} acceptable of {tally[0]} tries", flush=True)
    ranking(i, written, f", part {k}")
    return True


def redo_part(i, p, current, entry, args, concepts, lang, report):
    """(paragraph i with only part K regenerated, status), or (None, None) after saying
    why. The other parts keep their text and any hand fix made in them since."""
    k = args.part
    got = part_to_redo(i, p, current, entry, args)
    if got is None:
        return None, None
    run, _ = got
    unit = unit_args(args)
    text, n, fallback, lost = rewrite_unit(run, unit, concepts, lang, args.lead if k == 1 else None)
    note(report, f"{i} (part {k})", run, text, fallback, lost, lang, getattr(unit, "fmt", "text"))
    whole = with_part(current, p, entry, k, text, getattr(args, "fmt", "text"))
    fix.forget(args.output, {i}, within=entry["text"][k - 1])  # the hand fixes of that part
    entry["text"][k - 1] = text
    report.setdefault("parts", {})[str(i)] = entry
    return whole, f"part {k} of {len(entry['source'])} redone ({n} tries)"


def run_paragraphs(args, frame, paragraphs, kept, only, concepts, lang):
    output, t0 = [], time.time()
    fmt = getattr(args, "fmt", "text")
    report = {"untouched": [], "copied": [], "tells": [], "numbers": [], "symbols": [],
              "limits": [], "accents": []}
    sidecar = args.output + ".parts.json"
    try:
        with open(sidecar, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        saved = {}
    refused = args.output + ".refused.md"

    def keep_records():
        """The parts and the refused tries so far: a run that is cut loses neither."""
        saved.update(report.get("parts", {}))
        if saved or os.path.isfile(sidecar):
            with open(sidecar, "w", encoding="utf-8") as fh:
                json.dump(saved, fh, ensure_ascii=False, indent=1)
        if report.get("refused"):
            write_refused(refused, args.output, report["refused"])

    for i, p in enumerate(paragraphs, 1):
        if kept is not None and i not in only:
            output.append(kept[i - 1])
            continue
        if getattr(args, "part", None) is not None and args.candidates:
            if not write_part_candidates(i, p, kept[i - 1], saved.get(str(i)), args, concepts, lang):
                return 2
            output.append(kept[i - 1])
            continue
        if getattr(args, "part", None) is not None:
            text, status = redo_part(i, p, kept[i - 1], saved.get(str(i)), args, concepts,
                                     lang, report)
            if text is None:
                return 2
            output.append(text)
            print(f"Paragraph {i}: {status}", flush=True)
            continue
        if args.candidates:
            if blocks.kind(p, fmt) in blocks.PROSE and not title_block(p, fmt):
                write_candidates(args, i, p, concepts, lang)
            else:
                print(f"Paragraph {i}: no candidates for a {blocks.kind(p, fmt)} or a title")
            output.append(kept[i - 1])
            continue
        text, status = rewrite_block(i, p, args, concepts, lang, report)
        fix.forget(args.output, {i})  # written again: its hand fixes are gone
        if str(i) not in report.get("parts", {}):
            saved.pop(str(i), None)  # rewritten whole: its old parts no longer apply
        output.append(text)
        # saves after every paragraph
        blocks.write(args.output, blocks.unparse(frame, output + (kept or paragraphs)[i:]),
                     getattr(args, "template", None) or args.original)
        keep_records()
        print(f"Paragraph {i} of {len(paragraphs)}: {status} ({time.time() - t0:.0f} s)", flush=True)

    if not args.candidates:  # candidates change nothing, a --take made meanwhile included
        keep_records()
    if getattr(args, "part", None) is not None and not args.candidates:
        blocks.write(args.output, blocks.unparse(frame, output),
                     getattr(args, "template", None) or args.original)
    if args.candidates:
        print(f"\nCandidates in {args.output}.candidates/ — the output was not changed. Measure them\n"
              "joined and inside the whole text, then adopt one with --take N=FILE.")
        return 0
    print(f"\nWritten: {args.output}")
    if only is None and not report.get("refused") and os.path.isfile(refused):
        os.remove(refused)  # a full run with nothing refused: the file is an earlier run's
    if report["untouched"]:
        print("WARNING: kept as the original, why in brackets: " + "; ".join(report["untouched"])
              + ". A concept named there: check its spelling in the concepts file"
              + (f", and read what the refused tries wrote in {refused}: a faithful synonym "
                 "for an ordinary word («framework» -> «approach») means that word is too "
                 "strict for the concepts file (add the synonym with | or drop it)"
                 if report.get("refused") else "")
              + ". Otherwise, redo it with --only and more --tries.")
        alone = [f"{label}: " + ", ".join(f"{c} ({k} of {len(tries)} tries)"
                                          for c, k in only_problem(tries).most_common())
                 for label, _, tries in report.get("refused", []) if only_problem(tries)]
        if alone:
            print("  Tries with nothing wrong but one lost concept, so that concept is what "
                  "keeps the original there: " + "; ".join(alone) + ".")
    if report["copied"]:
        print("WARNING: every try copied long stretches of the original; the least copied one "
              "was kept: " + "; ".join(report["copied"]) + ". Redo them with --only and more "
              "--tries.")
    if report["numbers"]:
        print("WARNING: every try dropped or changed a figure; the closest was kept. Put the "
              "figure back by hand (a one-word fix): " + "; ".join(report["numbers"]) + ".")
    if report["limits"]:
        print("WARNING: every try changed a limit on a figure; the closest was kept. Put it back "
              "by hand («less than», «al menos»: a fix of one to three words): "
              + "; ".join(report["limits"]) + ".")
    if report["accents"]:
        print("WARNING: every try was written without accents. Those of «-ción» and of names are "
              "back; read for the others («energia») and put them back: "
              + "; ".join(report["accents"]) + ".")
    if report["symbols"]:
        print("WARNING: every try added markup the original does not have; the cleanest was "
              "kept. Delete the stray symbols by hand: " + "; ".join(report["symbols"]) + ".")
    if report["tells"]:
        print("WARNING: every try kept AI tells above --max-tells; the one with the fewest was "
              "kept: " + "; ".join(report["tells"]) + ".")
    strong = []
    for n, x in enumerate(output, 1):
        prose = blocks.prose_of(x, fmt)
        if (only is None or n in only) and prose and not title_block(x, fmt):
            hits = tells.find(prose, lang)
            if tells.flagged(hits):
                strong.append(f"{n} ({tells.summary(hits)})")
    if strong:
        print("AI tells left (scripts/tells.py shows them all; regenerate, don't fix by hand): "
              + "; ".join(strong))
    print("Next step: reread against the original and fix by hand what changed (HIP\n"
          "sometimes changes a detail, like «they clean» into «they wash the dishes»);\n"
          "then scripts/join.py.")
    return 0


def candidates_of(p, args, concepts, lang, tally):
    """Acceptable versions of block p, as many tries at a time as the server writes; tally[0]
    counts the tries. The caller stops when it has enough."""
    limit = args.candidates * args.tries
    while tally[0] < limit:
        batch = min(at_once(), limit - tally[0])
        for got in together(lambda: one_candidate(p, args, concepts, lang), batch):
            tally[0] += 1
            if got is not None:
                yield got


def one_candidate(p, args, concepts, lang):
    """(text, copied share) of one acceptable version of block p, or None. A list gets
    each item rewritten; a candidate with an item left as the original is not one."""
    fmt = getattr(args, "fmt", "text")
    if fmt != "marked" and blocks.kind(p, fmt) == "list":
        pairs = []
        for marker, item in blocks.items(p, fmt):
            if not short_item(item):
                text, _, fallback, _ = rewrite_unit(item, args, concepts, lang)
                if text == item or fallback:
                    return None
                item = text
            pairs.append((marker, item))
        r = blocks.rebuild(pairs, fmt)
        return r, copied_share(p, r)
    limit = getattr(args, "max_words", 0) or (AUTO_PARTS_WORDS if word_count(p, fmt) > AUTO_PARTS else 0)
    runs = parts(p, fmt, limit)
    if len(runs) > 1:  # a long paragraph: each candidate is built part by part, one paragraph
        out, unit = [], unit_args(args)
        for j, run in enumerate(runs, 1):
            text, _, fallback, _ = rewrite_unit(run, unit, concepts, lang,
                                                args.lead if j == 1 else None)
            if text == run or fallback:
                return None
            out.append(text)
        r = join_parts(out, p, fmt)
        plain = word.text_of if fmt == "docx" else (lambda t: t)
        return r, copied_share(plain(p), plain(r))
    problem, share, text, _ = one_try(p, args, concepts, lang, args.lead)
    return None if problem else (text, share)


def readable(text, fmt="text"):
    """A paragraph, a part or a candidate as its reader reads it."""
    plain = (word.text_of if fmt == "docx" else word.strip_placeholders if fmt == "marked"
             else latex.plain if fmt == "latex" else (lambda t: t))
    return plain(text)


def length(source, text, fmt="text"):
    """(words of the candidate, «91 words (+5)»): a journal's abstract has a limit, and HIP
    tends to write longer (a real abstract went from 169 to 183 words before joining)."""
    n, was = len(readable(text, fmt).split()), len(readable(source, fmt).split())
    return n, f"{n} words ({n - was:+d})"


def meaning_flags(source, text, fmt="text"):
    """What review.py flags first, for one candidate against what it rewrites: a negation
    added or lost, a claim made firmer, a comparison that may have flipped. A real part
    candidate came back with «without changing the energy cost» for «rather than lower
    energy cost»: its added «without» is the first thing to read. No flag proves nothing."""
    a, b = readable(source, fmt), readable(text, fmt)
    out = []
    for label, found in zip(("negation added", "negation lost"), check.negation_changes(a, b)):
        if found:
            out.append(label + " " + ", ".join(f"«{x}»" for x in sorted(set(found))))
    hedges, boosters = check.claim_changes(a, b)
    if hedges:
        out.append("hedge dropped " + ", ".join(f"«{x}»" for x in hedges))
    if boosters:
        out.append("claim firmer " + ", ".join(f"«{x}»" for x in boosters))
    return (out + check.comparison_changes(a, b) + check.bound_changes(a, b)
            + check.unit_changes(a, b) + check.direction_changes(a, b) + check.significance_changes(a, b)
            + check.order_changes(a, b) + check.method_changes(a, b) + check.scope_changes(a, b))


def ranking(i, written, label=""):
    """The candidates of paragraph i, fewest flags, then fewest tells, then shortest first."""
    if len(written) > 1:
        print(f"Paragraph {i}{label}, fewest flags and tells first (read them all against the "
              "original; measure before adopting): " + ", ".join(
                  f"{os.path.basename(path)} ({flags} flags, tells {score}, {words} words)"
                  for flags, score, words, path in sorted(written)), flush=True)


def write_candidates(args, i, p, concepts, lang="en"):
    """Up to N acceptable versions of paragraph i, each in its own file. A detector can
    score two samples of the same paragraph 0% and 100%; measuring several and keeping the
    one that passes adds no chat fingerprint, since the same base model wrote them all."""
    folder = args.output + ".candidates"
    os.makedirs(folder, exist_ok=True)
    found, tally, written = 0, [0], []
    for r, share in itertools.islice(candidates_of(p, args, concepts, lang, tally), args.candidates):
        found += 1
        fmt = getattr(args, "fmt", "text")
        ext = {"latex": ".tex", "docx": ".xml"}.get(fmt, ".txt")
        path = os.path.join(folder, f"p{i:02d}-{found}{ext}")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(r + "\n")
        if fmt == "docx":  # the paragraph's XML is for --take; this is for reading and measuring
            with open(path[:-4] + ".txt", "w", encoding="utf-8") as fh:
                fh.write(word.text_of(r) + "\n")
        hits = tells.find(blocks.prose_of(r, getattr(args, "fmt", "text")), lang)
        score = sum(w for _, w, _ in hits)
        flags = meaning_flags(p, r, fmt)
        words, grown = length(p, r, fmt)
        written.append((len(flags), score, words, path))
        print(f"Paragraph {i}: {path} (copied {share:.0%}, {grown}, tells {score}"
              + (f": {tells.summary(hits)}" if hits else "")
              + (f"; flags: {'; '.join(flags)}" if flags else "") + ")", flush=True)
    if found < args.candidates:
        print(f"Paragraph {i}: only {found} acceptable of {tally[0]} tries", flush=True)
    ranking(i, written)


def take(original, output, spec):
    """Paragraph N of the output becomes the text of FILE; everything else stays. A part
    candidate (it has a .part.json beside it) replaces only its part, so candidates of
    two parts of one paragraph add up instead of the second undoing the first."""
    n, _, path = spec.partition("=")
    if not n.isdigit() or not os.path.isfile(path):
        print("ERROR: --take needs N=FILE with an existing FILE", file=sys.stderr)
        return 2
    fmt = blocks.format_of(original)
    frame, paragraphs = blocks.parse(blocks.read(output), fmt)
    count = len(blocks.parse(blocks.read(original), fmt)[1])
    if count != len(paragraphs):
        print(f"ERROR: {output} has {len(paragraphs)} paragraphs and the original {count}; "
              "--take needs the same count", file=sys.stderr)
        return 2
    if not 1 <= int(n) <= len(paragraphs):
        print(f"ERROR: {output} has {len(paragraphs)} paragraphs", file=sys.stderr)
        return 2
    with open(path, encoding="utf-8-sig") as fh:
        new = fh.read().strip()
    # a list keeps its lines, and LaTeX its comments' line ends; a paragraph of text is one
    # line, as rewrite.py writes it
    keep_lines = fmt in ("latex", "docx") or blocks.kind(new) == "list"
    new = new if keep_lines else " ".join(new.split())
    source = blocks.parse(blocks.read(original), fmt)[1][int(n) - 1]
    sidecar = output + ".parts.json"
    try:
        with open(sidecar, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        saved = None
    try:
        with open(path + ".part.json", encoding="utf-8") as fh:
            part = json.load(fh)
    except (OSError, ValueError):
        part = None
    entry = (saved or {}).get(n)
    if part and entry and 1 <= part.get("part", 0) <= len(entry["text"]) and (
            fmt == "docx" or part["text"] in new):  # a candidate edited by hand is taken whole
        merged = merge_part(paragraphs[int(n) - 1], source, entry, part["part"], part["text"], fmt)
        if merged is not None:
            new = merged
    paragraphs[int(n) - 1] = new
    # a candidate may have been edited by hand: its figures are checked against the original
    plain = latex.plain if fmt == "latex" else word.text_of if fmt == "docx" else (lambda t: t)
    lost = numbers_lost(plain(source), plain(new))
    added = numbers_added(plain(source), plain(new))
    if lost or added:
        print(f"WARNING: paragraph {n} of {path} " + "; ".join(
            x for x in (lost and "lost the figures " + ", ".join(lost),
                        added and "adds the figures " + ", ".join(added)) if x)
              + " of the original. Put them back, or take another candidate.")
    blocks.write(output, blocks.unparse(frame, paragraphs), output)
    # The parts record follows: a part candidate updates its part; a whole one ends it.
    # So does the list of hand fixes: those of the text that was replaced are gone.
    within = None
    if saved is not None and n in saved:
        try:
            within = saved[n]["text"][part["part"] - 1]
            saved[n]["text"][part["part"] - 1] = part["text"]
        except (TypeError, KeyError, IndexError):
            within = None
            del saved[n]
        with open(sidecar, "w", encoding="utf-8") as fh:
            json.dump(saved, fh, ensure_ascii=False, indent=1)
    fix.forget(output, {int(n)}, within=within)
    print(f"Paragraph {n} of {output} now comes from {path}")
    return 0


def merge_part(current, p, entry, k, text, fmt):
    """`current` with its part k replaced by `text`, when the paragraph still holds that
    part as its parts record says; None if it does not (then the file is taken whole)."""
    if fmt == "docx":
        if word.text_of(join_parts(entry["text"], p, fmt)) != word.text_of(current):
            return None
    elif entry["text"][k - 1] not in current:
        return None
    return with_part(current, p, entry, k, text, fmt)

if __name__ == "__main__":
    sys.exit(main())
