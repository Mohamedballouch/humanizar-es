#!/usr/bin/env python3
"""Downloads the local model used by scripts/rewrite.py. Only once, ~4.6 GB.
Works the same on macOS, Linux and Windows (no extra packages).

  - Qwen3-4B-Base as GGUF Q8_0 (4.3 GB, Apache-2.0), from Hugging Face
  - the HIP adapter of Xu et al. 2026 already converted to GGUF (280 MB, Apache-2.0),
    from this repo's downloads (see THIRD_PARTY.md)

Needs llama.cpp:
  macOS and Linux:  brew install llama.cpp
  Windows:          winget install llama.cpp   (and open a new terminal afterwards)
  no brew or winget (a Linux server, a cloud session): --build-llama clones llama.cpp and
  builds llama-completion and llama-server from source into the model folder (git, cmake
  and a C++ compiler; about 10 minutes on 4 cores). rewrite.py finds them there. On Linux
  the build fits any CPU, because a cloud session can wake up on another machine; run again,
  --build-llama redoes a build that this CPU cannot run.

Already have Qwen3-4B-Base? Point HUMANIZE_BASE_MODEL at its .gguf (any quantization):
only the 280 MB adapter is downloaded, and the file is checked to be Qwen3-4B. A model in
Hugging Face format (safetensors) becomes a .gguf with llama.cpp's convert_hf_to_gguf.py.

A bigger model: HUMANIZE_BASE_MODEL a .gguf of Qwen3-8B-Base (say) and HUMANIZE_ADAPTER the
adapter trained for it, in GGUF (nothing is downloaded; the README says how to make it).

Destination: $HUMANIZE_MODEL_DIR or ~/.cache/humanizar-es/hip. If the
files are already there, it only verifies them. If it gets cut off, run it again: it
resumes where it stopped. It checks the free space first. Where huggingface.co is
blocked, HF_ENDPOINT points it to a mirror (the same variable huggingface_hub uses);
the sha256 check still applies. A connection the network refuses (a proxy's or a
firewall's 403 or 407, as in a sandboxed cloud session) is not retried: it names the hosts
to allow, Hugging Face's download host included, and the ways around it.

It runs on the CPU. HUMANIZE_GPU=1 runs it on the GPU, and this checks that llama.cpp
sees one: a build for the CPU alone does not (rebuild it with -DGGML_VULKAN=ON for most
GPUs, NVIDIA included, or -DGGML_CUDA=ON with CUDA 12.8+ for an RTX 50; a Mac build uses
Metal already).

Then it rewrites one short sentence, so a llama.cpp that rejects a flag or cannot load
the model fails here, with its error, and not in the middle of a text (--no-test skips it).

usage:
  python3 scripts/install_model.py        (on Windows: python or py)
  python3 scripts/install_model.py --build-llama
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rewrite  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

HF = (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
BASE_URL = HF + "/mradermacher/Qwen3-4B-Base-GGUF/resolve/main/Qwen3-4B-Base.Q8_0.gguf"
BASE_SHA = "4498bfc249d7597bef6e4bff1637c4cb9c6434974cada81b68a26974e23be977"
ADAPTER_URL = "https://github.com/ervin-mo/humanizar-es/releases/download/modelo-hip/hip-qwen3-4b-base-q8_0.gguf"
ADAPTER_SHA = "2f120a1f9e1f7d97e5a011a13c6dde127ce08c12edc96efba4bf97542ffdd99c"
LLAMA_REPO = "https://github.com/ggml-org/llama.cpp"
CHUNK = 1 << 20
SIZES = {rewrite.BASE: 4.4e9, rewrite.ADAPTER: 0.3e9}  # rounded up, for the space check


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(CHUNK * 8), b""):
            h.update(piece)
    return h.hexdigest()


class Redirects(urllib.request.HTTPRedirectHandler):
    """Remembers every URL a download is sent on to: Hugging Face answers from a CDN host,
    and a refusal must name the host that was refused."""

    def __init__(self, seen):
        self.seen = seen

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.seen.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def refused(error):
    """(status, by_proxy) when the network refused the connection, so that retrying cannot
    help: a proxy that would not open the tunnel (urllib's «Tunnel connection failed: 403»),
    or a 403 or 407 answer. None for anything else, which is worth retrying."""
    m = re.search(r"Tunnel connection failed: (\d{3})", str(error))
    if m:
        return int(m.group(1)), True
    if isinstance(error, urllib.error.HTTPError) and error.code in (403, 407):
        return error.code, error.code == 407
    return None


# Where the first host sends the file on, for a refusal that came before the redirect.
SENT_ON_TO = {"huggingface.co": "its download host under hf.co (such as us.aws.cdn.hf.co)",
              "github.com": "release-assets.githubusercontent.com"}


def refusal_message(name, seen, status, by_proxy):
    """What to tell the user when the network refuses a download: which host, why retrying
    will not help, which hosts to allow (or, on a 407, the proxy's login) and the ways around
    it. A 403 inside the connection may come from the server or from a proxy that reads
    HTTPS, so it is not blamed on the network alone."""
    hosts = list(dict.fromkeys(urllib.parse.urlsplit(u).hostname for u in seen))
    if status == 407:
        what = f"the proxy refused the connection to {hosts[-1]} (407)"
        cause = "it asks for a login"
        ways = ["give the proxy its login in HTTPS_PROXY (http://user:password@host:port), "
                "then run this again"]
    else:
        if by_proxy:
            what = f"the network refused the connection to {hosts[-1]} ({status} from the proxy)"
            cause = "a firewall or a sandbox's network policy blocks it"
        else:
            what = f"{hosts[-1]} refused the download ({status})"
            cause = "a filtering proxy, a firewall or the server itself refuses it"
        allow = " and ".join(hosts)
        if len(hosts) == 1 and hosts[0] in SENT_ON_TO:
            allow += " and " + SENT_ON_TO[hosts[0]]
        ways = [f"allow {allow} in that network's settings (in a cloud session, the "
                "environment's network access), then run this again"]
    if name == rewrite.BASE:
        ways += ["set HF_ENDPOINT to a Hugging Face mirror this network reaches",
                 "copy a Qwen3-4B-Base .gguf here and set HUMANIZE_BASE_MODEL to it"]
    ways += [f"download {seen[0]} on another computer and copy it into {rewrite.MODEL_DIR} "
             f"as {name} (it is checked by its sha256)"]
    return (f"ERROR: {what}, so {name} cannot be downloaded from here, and retrying will not "
            f"help: {cause}. Either:\n" + "\n".join("  - " + w for w in ways))


def download(name, url, sha, tries=3):
    final = os.path.join(rewrite.MODEL_DIR, name)
    if os.path.isfile(final):
        print(f"verifying {name} ...", flush=True)
        if sha256(final) == sha:
            print(f"already there: {name}")
            return
        aside = final + ".mismatch"  # never delete a file someone may have put there
        os.replace(final, aside)
        print(f"{final} is not the expected file; it is now {aside}. If it is your own copy of "
              "Qwen3-4B-Base, delete the download and set HUMANIZE_BASE_MODEL to that file.")
    partial = final + ".part"
    expected = 0  # the full size, as the server last reported it
    for attempt in range(1, tries + 1):
        have = os.path.getsize(partial) if os.path.isfile(partial) else 0
        req = urllib.request.Request(url, headers={"User-Agent": "humanize-research"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        seen = [url]
        try:
            with urllib.request.build_opener(Redirects(seen)).open(req, timeout=60) as r:
                if have and r.status != 206:  # the server does not resume: from scratch
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                expected = total if total > have else expected
                print(f"Downloading {name} ({total / 1e9:.2f} GB) ...", flush=True)
                with open(partial, "ab" if have else "wb") as fh:
                    done, t0, last = have, time.time(), 0.0
                    for piece in iter(lambda: r.read(CHUNK), b""):
                        fh.write(piece)
                        done += len(piece)
                        if time.time() - last > 2:
                            last = time.time()
                            speed = (done - have) / max(last - t0, 1e-3) / 1e6
                            pct = f"{100 * done / total:5.1f}%" if total else ""
                            print(f"\r  {pct} {done / 1e9:.2f} GB  {speed:.1f} MB/s   ",
                                  end="", flush=True)
            if total and done < total:  # the server closed early without an error: resume
                raise OSError(f"closed at {done / 1e9:.2f} of {total / 1e9:.2f} GB")
            print()
            break
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:  # it was already complete
                break
            why = refused(e)
            if why:
                sys.exit(refusal_message(name, seen, *why))
            print(f"\n  HTTP error {e.code}; retry {attempt} of {tries} ...", flush=True)
            time.sleep(3)
        except OSError as e:
            why = refused(e)
            if why:
                sys.exit(refusal_message(name, seen, *why))
            print(f"\n  connection dropped ({e}); retry {attempt} of {tries} ...", flush=True)
            time.sleep(3)
    else:
        sys.exit(f"ERROR: could not download {name}. Check the connection and run it again.")
    print(f"verifying {name} ...", flush=True)
    if sha256(partial) != sha:
        size = os.path.getsize(partial)
        if expected and size < expected:  # incomplete, not corrupted: keep it to resume
            sys.exit(f"ERROR: {name} is incomplete ({size / 1e9:.2f} GB). Run it again: it "
                     "resumes from there.")
        os.remove(partial)
        sys.exit(f"ERROR: {name} arrived corrupted (sha256 mismatch). Run it again.")
    os.replace(partial, final)


GGUF_TYPES = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?",
              10: "<Q", 11: "<q", 12: "<d"}
WANTED = ("general.architecture", "general.name", "general.basename", "general.finetune",
          "general.size_label", "qwen3.embedding_length", "qwen3.block_count", "adapter.type")


def gguf_info(path):
    """A few header values of a GGUF file (architecture, name, size), read without loading
    the model: enough to tell Qwen3-4B-Base from another model."""
    info = {}
    with open(path, "rb") as fh:
        if fh.read(4) != b"GGUF":
            raise ValueError("not a GGUF file")
        version, _tensors, count = struct.unpack("<IQQ", fh.read(20))
        if version < 2:
            raise ValueError(f"GGUF version {version} is too old")

        def string():
            n = struct.unpack("<Q", fh.read(8))[0]
            return fh.read(n).decode("utf-8", "replace")

        def value(kind):
            if kind == 8:
                return string()
            if kind == 9:  # an array: skipped, it is the tokenizer's
                sub, n = struct.unpack("<IQ", fh.read(12))
                for _ in range(n):
                    value(sub)
                return None
            fmt = GGUF_TYPES[kind]
            return struct.unpack(fmt, fh.read(struct.calcsize(fmt)))[0]

        for _ in range(count):
            key = string()
            v = value(struct.unpack("<I", fh.read(4))[0])
            if key in WANTED:
                info[key] = v
                if all(k in info for k in WANTED[:2] + WANTED[5:6]):
                    break
    return info


def check_adapter(path):
    """(problem, architecture) of an adapter the user brings: a LoRA in GGUF."""
    try:
        info = gguf_info(path)
    except (OSError, ValueError, struct.error, KeyError) as e:
        return f"{path} could not be read as a GGUF file ({e})", None
    if info.get("adapter.type") != "lora":
        return (f"{path} is not a LoRA adapter in GGUF. Convert the adapter's safetensors with "
                "llama.cpp's convert_lora_to_gguf.py (see the README)."), None
    return None, info.get("general.architecture")


def check_base(path, adapter_arch=None):
    """(problem, warning) about a base model the user brings. Without an adapter of their own
    the HIP adapter needs Qwen3-4B; with one (adapter_arch is its architecture) the model must
    be the one it was trained on, which llama.cpp checks when it loads them. The method needs
    the base model, not the chat one."""
    try:
        info = gguf_info(path)
    except (OSError, ValueError, struct.error, KeyError) as e:
        return f"{path} could not be read as a GGUF model ({e})", None
    arch, width = info.get("general.architecture"), info.get("qwen3.embedding_length")
    if adapter_arch:
        if arch != adapter_arch:
            return f"{path} is {arch or 'an unknown architecture'}, and your adapter is {adapter_arch}.", None
    elif arch != "qwen3" or (width and width != 2560):
        return (f"{path} is {arch or 'an unknown architecture'}"
                + (f" with width {width}" if width else "")
                + "; the HIP adapter needs Qwen3-4B (qwen3, width 2560)."), None
    label = " ".join(str(info.get(k, "")) for k in ("general.name", "general.basename",
                                                     "general.finetune")).lower()
    chat = "instruct" in label or "chat" in label or (arch == "qwen3" and "base" not in label)
    if chat:
        return None, (f"{path} calls itself «{info.get('general.name', '?')}», not a base model. "
                      "A chat model's training is what detectors recognize: the method needs the "
                      "base model (Qwen3-8B-Base, not Qwen3-8B).")
    return None, None


def bytes_missing(folder, own_base=False, own_adapter=False):
    """What is left to download, counting what a cut download already saved."""
    need = 0
    for name, size in SIZES.items():
        if (own_base and name == rewrite.BASE) or (own_adapter and name == rewrite.ADAPTER):
            continue
        final = os.path.join(folder, name)
        if not os.path.isfile(final):
            part = final + ".part"
            need += max(0, size - (os.path.getsize(part) if os.path.isfile(part) else 0))
    return need


def gpu_devices():
    """The GPUs this llama.cpp can use («CUDA0: NVIDIA GeForce RTX 3060 (12 GB …)»), [] when
    it was built for the CPU alone, None when it cannot say (no --list-devices)."""
    llama = rewrite.llama_binary()
    cmd = ([sys.executable] if llama.endswith(".py") else []) + [llama, "--list-devices"]
    try:
        r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for out in (r.stdout, r.stderr):
        lines = out.splitlines()
        for i, line in enumerate(lines):
            if line.strip() == "Available devices:":
                return [x.strip() for x in lines[i + 1:]  # a CPU build lists «(none)»
                        if x[:1].isspace() and x.strip() and x.strip() != "(none)"]
    return None


def missing_build_tools():
    """What --build-llama needs and this computer lacks. On Windows cmake finds Visual
    Studio's compiler itself, so only git and cmake are looked for there."""
    tools = [("git", ("git",)), ("cmake", ("cmake",))]
    if os.name != "nt":
        tools.append(("a C++ compiler", ("c++", "g++", "clang++")))
    return [what for what, names in tools if not any(shutil.which(n) for n in names)]


# Linux servers, containers and cloud sessions are what --build-llama is for, and the ones
# whose disk can wake up on another CPU.
ANY_CPU = sys.platform.startswith("linux")


def clone_command(src, ref=None):
    return (["git", "clone", "--depth", "1"] + (["--branch", ref] if ref else [])
            + [LLAMA_REPO, src])


def build_commands(src, jobs, any_cpu=None, again=False):
    """Build the two tools the skill runs, for the CPU. To build for a GPU, add
    -DGGML_VULKAN=ON or -DGGML_CUDA=ON to the first line and run both by hand (README, «Have
    a GPU?»). any_cpu: True builds the CPU code once per family of CPUs and llama.cpp picks
    one as it starts; False, for this CPU alone (llama.cpp's own default); None leaves the
    default unsaid. again: compile what is already compiled, which make would keep (the
    flags are the same, «-march=native», but not the CPU)."""
    build = os.path.join(src, "build")
    kind = [] if any_cpu is None else [
        "-DGGML_NATIVE=" + ("OFF" if any_cpu else "ON"),
        "-DGGML_BACKEND_DL=" + ("ON" if any_cpu else "OFF"),
        "-DGGML_CPU_ALL_VARIANTS=" + ("ON" if any_cpu else "OFF")]
    return [["cmake", "-S", src, "-B", build, "-DCMAKE_BUILD_TYPE=Release",
             "-DLLAMA_CURL=OFF", "-DLLAMA_BUILD_TESTS=OFF"] + kind,
            ["cmake", "--build", build, "--config", "Release", "-j", str(jobs)]
            + (["--clean-first"] if again else [])
            + ["--target", "llama-completion", "llama-server"]]


def build_llama(ref=None, run=subprocess.run, rebuild=False):
    """llama.cpp built from source into the model folder, for a computer without brew or
    winget: the llama-completion it built (or found already there, unless rebuild), or None
    after saying why not. The output of git and cmake goes to a log next to it, whose end is
    printed if a step fails. A compiler too old for some CPU builds for this one alone."""
    found = rewrite.llama_binary()
    if found and not rebuild:
        print(f"llama.cpp is already there: {found}")
        return found
    missing = missing_build_tools()
    if missing:
        print("ERROR: --build-llama needs " + ", ".join(missing) + ". On Ubuntu or Debian: "
              "sudo apt install git cmake build-essential; on Fedora: sudo dnf install git "
              "cmake gcc-c++.")
        return None
    src = rewrite.built_llama_dir()
    os.makedirs(os.path.dirname(src), exist_ok=True)
    if shutil.disk_usage(os.path.dirname(src)).free < 1e9:
        print(f"ERROR: building llama.cpp needs about 1 GB free in {os.path.dirname(src)}.")
        return None
    log = src + "-build.log"
    print(f"Building llama.cpp from source in {src}: about 10 minutes on 4 cores. "
          f"Progress goes to {log}.", flush=True)
    jobs = os.cpu_count() or 2
    with open(log, "w", encoding="utf-8", errors="replace") as fh:
        def steps(cmds):
            for cmd in cmds:
                print("  " + " ".join(cmd), flush=True)
                fh.write("$ " + " ".join(cmd) + "\n")
                fh.flush()
                if run(cmd, stdout=fh, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL).returncode:
                    return False
            return True
        done = os.path.isdir(os.path.join(src, ".git")) or steps([clone_command(src, ref)])
        if done:
            done = steps(build_commands(src, jobs, True if ANY_CPU else None, rebuild))
            if not done and ANY_CPU:
                print("That did not build for every CPU (an old compiler cannot): building for "
                      "this CPU only.", flush=True)
                done = steps(build_commands(src, jobs, False, True))
    built = rewrite.built_binary("llama-completion") if done else None
    if not built:
        with open(log, encoding="utf-8", errors="replace") as fh:
            tail = "".join(fh.readlines()[-15:])
        print(f"ERROR: the build did not make llama-completion. The end of {log}:\n{tail}")
        return None
    print(f"Built: {built}")
    return built


def smoke_test(rebuild=None):
    """One short rewrite with the real model: 0 if llama.cpp runs it, 1 with its error.
    rebuild (--build-llama) builds the one in the model folder again if it was made for
    another CPU, and the test is run once more."""
    sentence = "The small town hosts a market every Saturday morning in the main square."
    print("\nTesting one rewrite (10-60 s) ...", flush=True)
    try:
        out = rewrite.rewrite_paragraph(sentence, threads=4)
    except rewrite.WrongCPU as e:
        if rebuild and rewrite.is_built_here():
            print("The llama.cpp in the model folder was built for another CPU: building it again.")
            return smoke_test() if rebuild() else 1
        print(f"ERROR: {e}")
        return 1
    except rewrite.LlamaError as e:
        print(f"ERROR: the model is downloaded but llama.cpp could not run it.\n{e}")
        return 1
    if len(out.split()) < 5:
        print(f"WARNING: llama.cpp ran but wrote almost nothing: {out!r}. Update llama.cpp.")
        return 1
    print(f"  {sentence}\n  -> {out}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Downloads and checks the local model.")
    ap.add_argument("--no-test", action="store_true", help="skip the test rewrite at the end")
    ap.add_argument("--build-llama", action="store_true",
                    help="no brew or winget? build llama.cpp from source into the model folder "
                         "(git, cmake, a C++ compiler; about 10 minutes on 4 cores); "
                         "builds it again if this CPU cannot run the one there")
    ap.add_argument("--llama-ref", metavar="TAG",
                    help="with --build-llama: the llama.cpp tag or branch to build (default: "
                         "its latest commit). Delete the folder it built to build another")
    args = ap.parse_args()
    if args.build_llama and not build_llama(args.llama_ref):
        return 1
    if not rewrite.llama_binary():
        print("ERROR: llama.cpp is missing. " + rewrite.HOW_TO_INSTALL_LLAMA)
        return 1
    os.makedirs(rewrite.MODEL_DIR, exist_ok=True)
    own = os.environ.get("HUMANIZE_BASE_MODEL")
    own_adapter = os.environ.get("HUMANIZE_ADAPTER")
    adapter_arch = None
    if own_adapter:
        if not os.path.isfile(own_adapter):
            print(f"ERROR: HUMANIZE_ADAPTER is {own_adapter}, and there is no file there.")
            return 1
        if not own:
            print("ERROR: HUMANIZE_ADAPTER needs HUMANIZE_BASE_MODEL: the base model it was "
                  "trained for (the 4.3 GB download is Qwen3-4B-Base only).")
            return 1
        problem, adapter_arch = check_adapter(own_adapter)
        if problem:
            print(f"ERROR: {problem}")
            return 1
        print(f"Your adapter: {own_adapter}")
    if own:
        if not os.path.isfile(own):
            print(f"ERROR: HUMANIZE_BASE_MODEL is {own}, and there is no file there.")
            return 1
        problem, warning = check_base(own, adapter_arch)
        if problem:
            print(f"ERROR: {problem}")
            return 1
        print(f"Your base model: {own}" + (f"\nWARNING: {warning}" if warning else ""))
    need = bytes_missing(rewrite.MODEL_DIR, own_base=bool(own), own_adapter=bool(own_adapter))
    free = shutil.disk_usage(rewrite.MODEL_DIR).free
    if need > free:
        print(f"ERROR: the model needs {need / 1e9:.1f} GB more and {rewrite.MODEL_DIR} has "
              f"{free / 1e9:.1f} GB free. Free some space, or set HUMANIZE_MODEL_DIR to a "
              "folder on another disk.")
        return 1
    if not own_adapter:
        download(rewrite.ADAPTER, ADAPTER_URL, ADAPTER_SHA)
    if not own:
        download(rewrite.BASE, BASE_URL, BASE_SHA)
    print(f"\nReady: {rewrite.MODEL_DIR}")
    for path in (rewrite.adapter_path(), rewrite.base_model_path()):
        print(f"  {path}  {os.path.getsize(path) / 1e9:.2f} GB")
    print(f"  llama.cpp: {rewrite.llama_binary()}")
    found = None if rewrite.device_args()[1] == "0" else gpu_devices()
    pinned = os.environ.get("HUMANIZE_GPU_DEVICE", "").strip()
    if found and pinned:  # the run uses only that one; say so, and warn on a typo
        mine = [d for d in found if d.split(":")[0] == pinned]
        if not mine:
            print(f"WARNING: HUMANIZE_GPU_DEVICE is {pinned}, and llama.cpp lists "
                  + "; ".join(d.split(":")[0] for d in found) + ".")
        found = mine or found
    if rewrite.device_args()[1] == "0":
        print("  runs on: the CPU (HUMANIZE_GPU=1 runs it on a GPU)")
    elif found == []:
        print("  runs on: the CPU\nWARNING: HUMANIZE_GPU is set, but this llama.cpp sees no GPU: "
              "it was built for the CPU alone. Rebuild it with -DGGML_VULKAN=ON (most GPUs, "
              "NVIDIA included) or -DGGML_CUDA=ON (NVIDIA; an RTX 50 needs CUDA 12.8+).")
    else:
        print("  runs on: the GPU" + (f" ({'; '.join(found)})" if found else ""))
    server = rewrite.server_binary()
    if server:
        on = rewrite.server_slots()
        print(f"  llama-server: {server}"
              + ("" if on else " (HUMANIZE_SERVER=1 loads the model once per run, not per try)"))
    elif os.environ.get("HUMANIZE_SERVER"):
        print("WARNING: HUMANIZE_SERVER is set, but there is no llama-server next to "
              "llama-completion or on the PATH: every try runs llama-completion.")
    if args.no_test:
        return 0
    return smoke_test((lambda: build_llama(rebuild=True)) if args.build_llama else None)


if __name__ == "__main__":
    sys.exit(main())
