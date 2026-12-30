from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

source = Path("packages/TelegramHost/pages.py")
patch = Path(__file__).with_name("pages.patch").resolve()
revision = "21580d37fcdb1ce86f593677f11a4b1702316001"
patch_sha = "f0cb318861cc3dfa0142f90871edcdfa37c68f7c1fcb7f74b125ebcc6e1f1f3a"
before_sha = "4b4e65c1640b5d1f87d92c28299eebebd0c4959d080ca4793a07a448344c671e"
after_sha = "19e73383619a05fb51ca786204ffe7bd5386563940c634194858b73f61813f51"
targets = ("settings.selectcolor.parent", "share.modal")
control = "settings.selectcolor"
pages = (*targets, control)
themes = ("day", "night")


def check(ok):
    if not ok:
        raise ValueError()


def table(text):
    heading = "| Page | Opened | Shows | Not available | Its caller gives | Asked for in vain | Errors in the log |\n|---|---|---|---|---|---|---|\n"
    head, marker, body = text.partition(heading)
    check(marker and len(text) <= 1_000_000)
    rows = {}
    split = False
    for line in body.rstrip("\n").split("\n"):
        check(line.startswith("| ") and line.endswith(" |"))
        cells = line[2:-2].split(" | ")
        check(len(cells) == 7)
        label, opened, shown = cells[:3]
        name = re.fullmatch(r"`([a-z.]+)`(?: \((day|night)\))?", label)
        check(name and name[1] in pages)
        split |= name[2] is not None
        if opened == "yes":
            state = "opened"
        elif opened == "no: its library refuses the sample account" or re.fullmatch(r"no: needs .+ from its caller", opened):
            state = "refused"
        elif opened.startswith("crashes: "):
            state = "crashed"
        elif opened == "hangs":
            state = "hung"
        else:
            state = "invalid"
        count = re.fullmatch(r"([2-9]|[1-9][0-9]{1,5}) texts", shown)
        texts = int(count[1]) if count else int(bool(re.fullmatch(r"one text: “.+”", shown)))
        for theme in (name[2],) if name[2] else themes:
            key = name[1], theme
            check(key not in rows)
            rows[key] = (state, texts)
    check(len(rows) == len(pages) * len(themes))
    totals = [line for line in head.split("\n") if line.startswith(f"{len(pages)} pages, by ")]
    labels = themes if split else ("day and night",)
    valid = len(totals) == len(labels)
    for label, line in zip(labels, totals):
        theme = label if split else "day"
        opened = sum(rows[page, theme][0] == "opened" for page in pages)
        refused = sum(rows[page, theme][0] == "refused" for page in pages)
        valid &= opened + refused == len(pages)
        valid &= line.startswith(f"{len(pages)} pages, by {label}: {opened} opened, {refused} not opened, 0 crashed, 0 hung. ")
    return rows, valid


def expected(before, after):
    return all(before[page, theme] == ("refused", 0) for page in targets for theme in themes) and all(
        after[page, theme][0] == "opened" and after[page, theme][1] > 0 for page in pages for theme in themes
    ) and all(before[control, theme] == after[control, theme] for theme in themes)


def prepare(folder, digest):
    check(source.resolve() == Path.cwd() / source and not folder.resolve().is_relative_to(Path.cwd()))
    check(digest(source) == before_sha and digest(patch) == patch_sha)
    after = folder / source
    after.parent.mkdir(parents=True)
    shutil.copy(source, after)
    subprocess.run(["git", "apply", "--unidiff-zero", "--include=" + str(source), patch], cwd=folder,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)
    check(digest(after) == after_sha)
    return after


def compare(program, fingerprint, scratch, isolated, digest):
    started = time.monotonic()
    runs = {}
    valid = True
    with tempfile.TemporaryDirectory(dir=scratch, prefix="pages-") as work:
        after = prepare(Path(work), digest)
        print(f"pages_revision={revision} pages_program_sha256={fingerprint}")
        for phase, file, sha in (("before", source, before_sha), ("after", after, after_sha)):
            stage = "stress-pages-" + phase
            try:
                check(digest(program) == fingerprint and time.monotonic() - started < 130)
                with tempfile.TemporaryDirectory(dir=work) as temporary, tempfile.NamedTemporaryFile(
                    dir=source.parent, prefix=".tc-pages-", suffix=".py"
                ) as script:
                    folder = Path(temporary)
                    report = folder / "pages.md"
                    script.write(file.read_bytes())
                    script.flush()
                    path = Path(script.name).resolve()
                    check(path.parent == source.resolve().parent and digest(path) == sha)
                    code = isolated(folder, stage, "95s", ["/usr/bin/python3", "-IBu", path, "--program", program,
                                    "--output", report, "--only", *pages, "--jobs", "1", "--fail-on-crash-or-hang"])
                    rows, totals_ok = table(report.read_text(encoding="utf-8"))
                    for page in pages:
                        for theme in themes:
                            state, texts = rows[page, theme]
                            print(f"stage={stage} page={page} theme={theme} state={state} texts={texts}")
                    valid &= code == 0 and totals_ok and digest(path) == sha
                    runs[phase] = rows
                check(not path.exists() and digest(source) == before_sha and digest(program) == fingerprint)
            except Exception:
                print(f"stage={stage} failure=measurement")
                valid = False
    elapsed = time.monotonic() - started
    passed = valid and elapsed <= 240 and expected(runs["before"], runs["after"])
    print(f"stage=pages passed={int(passed)} elapsed_s={elapsed:.1f}")
    return passed
