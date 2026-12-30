from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

base = "1188f368649d6247357b39959d5df573be8c0ef4"
tip = "a070c0d9ae9318b8325c82c72261760cda6facec"
hashes = {
    base: "28b1437de9a7623cd302c8566824184608b74880bb2a83faa50f13044458f6f8",
    tip: "7e0a2b20d3f9c20790ec418b48b445fe95a34bf90757a24e1f1041778f740258",
}
here = Path(__file__).resolve().parent
scratch = Path(os.environ["RUNNER_TEMP"]) / "v6"
sources = Path("packages/ChatCore/Tests")
subject = sources / "ChatCoreTests/ChatPresentationDocumentTests.swift"
target = "ChatCoreTests.ChatPresentationDocumentTests/testDatesAreWrittenInTheRegionOfTheSystem"
adjacent = ["ChatMessageRulesTests.ChatMessageFactsTests/testADate" + end for end in (
    "IsReadInTheTimeOfTheReader", "OfAScheduledMessageDependsOnWhereItIsShown")]
counts = {"AlbumGeometryTests": 8, "ChatCoreTests": 37, "ChatMessageRulesTests": 58, "DraftSavesTests": 22, "HistoryPointerTests": 4}


def require(ok):
    if not ok:
        raise RuntimeError()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(tree):
    require(digest(subject) == hashes[tree])
    subprocess.run(["git", "diff", "--quiet", "--ignore-submodules=all", tree, "--", ".", ":(exclude).github"], check=True)


def inventory():
    cases = {}
    modules = Counter()
    for path in sources.glob("*/*.swift"):
        source = path.read_text()
        owner, = re.findall(r"\bclass (\w+): XCTestCase\b", source)
        module = path.parent.name
        methods = re.findall(r"\bfunc (test\w+)\(\)", source)
        require(methods)
        for method in methods:
            short = owner + "." + method
            require(short not in cases)
            cases[short] = module + "." + owner + "/" + method
            modules[module] += 1
    require(modules == counts and {target, *adjacent} <= set(cases.values()))
    return cases


def executable():
    root = scratch / "chatcore"
    layouts = ["x86_64-unknown-linux-gnu/debug", "x86_64-linux-gnu/debug", "out/Products/Debug",
               "out/Products/Debug-linux", "out/Products/Debug-linux-x86_64"]
    candidates = [root / layout / "ChatCorePackageTests.xctest" for layout in layouts]
    binary, = [file for file in candidates if file.exists() or file.is_symlink()]
    require(binary.resolve(strict=True) == binary and binary.is_file() and os.access(binary, os.X_OK))
    with binary.open("rb") as stream:
        header = stream.read(20)
        require(header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00")
    return binary


def discovery(text, expected):
    names = [line.strip() for line in text.splitlines() if "/" in line and not line.startswith("/")]
    print(f"discovered={len(names)} expected={len(expected)}")
    require(sorted(names) == sorted(expected.values()))


def exact_difference(error):
    method = target.split(".", 1)[1].replace("/", ".")
    diagnostic = re.fullmatch(
        r"(?:.*/)?ChatPresentationDocumentTests\.swift:12(?::\d+)?: error: (?:ChatCoreTests\.)?" + re.escape(method) +
        r'\s*:\s*XCTAssertEqual failed: \("Optional\("([^"]+)"\)"\) is not equal to \("Optional\("([^"]+)"\)"\)\s*-?\s*', error)
    print(f"base_assertion_recognized={int(bool(diagnostic))} nbsp={error.count(chr(160))} narrow_nbsp={error.count(chr(8239))}")
    require(diagnostic)
    actual, expected = diagnostic.groups()
    require(re.fullmatch(r"Dec 24, 2025(?: at|,)? 11:00:00\u202fAM", expected))
    require(actual == expected.replace("\u202f", "\u00a0"))
    print("base_difference=exact actual=U+00A0 expected=U+202F count=1")


def result(stage, code, text, cases, negative=False):
    events = []
    errors = []
    for line in text.splitlines():
        if "error:" in line:
            errors.append(line)
        if line.startswith("Test Case "):
            match = re.fullmatch(r"Test Case '(?:(\w+)\.)?(\w+\.test\w+)' (started|passed|failed|skipped)\b.*", line)
            require(match)
            module, short, state = match.groups()
            require(short in cases and (not module or module == cases[short].split(".")[0]))
            events.append((short, state))
    totals = Counter(state for _, state in events)
    print(f"stage={stage} started={totals['started']} passed={totals['passed']} failed={totals['failed']} skipped={totals['skipped']} errors={len(errors)}")
    wanted = "failed" if negative else "passed"
    require(cases and len(events) == 2 * len(cases))
    require(sorted(case for case, state in events if state == "started") == sorted(cases))
    for first, last in zip(events[::2], events[1::2]):
        require(first[1] == "started" and last == (first[0], wanted))
    if negative:
        require(code == 1 and list(cases.values()) == [target] and len(errors) == 1)
        exact_difference(errors[0])
    else:
        require(code == 0 and not errors)


def execute(stage, mode, minutes, *args, locale="C.UTF-8", reserve=0):
    before = time.monotonic()
    duration = min(minutes * 60, int(os.environ["VERIFY_DEADLINE"]) - int(time.time()) - 60 - reserve * 60)
    require(duration > 0)
    print(f"stage={stage} start=1 limit={duration} locale={locale} disk_mib={shutil.disk_usage(scratch).free // 1048576}")
    with tempfile.TemporaryDirectory(dir=scratch, prefix=stage + "-") as folder:
        log = Path(folder) / "process.log"
        with log.open("wb") as stream:
            code = subprocess.run(["bash", here / "isolated.sh", folder, str(duration), locale, mode, *args],
                                  stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=duration + 30).returncode
        text = log.read_text(errors="replace")
        ready = text.splitlines().count("isolation=ready")
        print(f"stage={stage} exit={code} seconds={int(time.monotonic() - before)} isolation={ready}")
        require(ready == 1 and time.monotonic() - before < duration + 20)
        if mode != "tests":
            print(f"stage={stage} compile={text.count('Compiling ')} link={text.count('Linking ')} errors={text.count('error:')} disk_full={int('No space left' in text)}")
            if code:
                markers = ("undefined reference", "undefined symbol", "no such module", "cannot find", "could not resolve",
                           "failed to download", "lock file", "signal 9", "permission denied", "not found")
                print(" ".join(key.replace(" ", "_") + "=" + str(text.lower().count(key)) for key in markers))
            require(code == 0)
        return code, text


def compare():
    started = int(os.environ["VERIFY_STARTED"])
    deadline = int(os.environ["VERIFY_DEADLINE"])
    require(started <= time.time() < deadline <= started + 280 * 60)
    require(Path.cwd() == here.parents[1] == Path(os.environ["GITHUB_WORKSPACE"]) and os.uname().machine == "x86_64")
    require(scratch.resolve(strict=True) == scratch and not (scratch / "chatcore").exists() and not (scratch / "chatcore").is_symlink())
    validate(base)
    cases = inventory()
    print(f"source_cases={len(cases)} modules={len(counts)}")
    execute("native", "native", 60, reserve=100)
    execute("bridge", "bridge", 65, reserve=85)
    previous = None
    for phase, tree in (("base", base), ("tip", tip)):
        if phase == "tip":
            patch = scratch / "change.patch"
            require(digest(patch) == "bc6729f9417440f9cd1247bd5c19aee11674848bcc6ccea765307de2681b9714")
            subprocess.run(["git", "apply", patch], check=True)
        validate(tree)
        require(inventory() == cases)
        execute(phase + "-build", "build", 135 if phase == "base" else 45, reserve=25 if phase == "base" else 12)
        binary = executable()
        fingerprint = digest(binary)
        print(f"phase={phase} xctest_sha256={fingerprint}")
        require(previous != fingerprint)
        previous = fingerprint
        code, text = execute(phase + "-list", "tests", 2, binary, "--list-tests")
        require(code == 0)
        discovery(text, cases)
        for label, name, locale in [
            ("date", target, "C.UTF-8"), ("reader", adjacent[0], "C.UTF-8"), ("scheduled", adjacent[1], "C.UTF-8"),
        ] + ([("uk", target, "en_GB.UTF-8"), ("ru", target, "ru_RU.UTF-8")] if phase == "tip" else []):
            stage = phase + "-" + label
            code, text = execute(stage, "tests", 3, binary, name, locale=locale)
            result(stage, code, text, {key: value for key, value in cases.items() if value == name}, phase == "base" and name == target)
        if phase == "tip":
            code, text = execute("tip-all", "tests", 20, binary)
            result("tip-all", code, text, cases)
        require(fingerprint == digest(binary))
        validate(tree)
    require(time.time() < deadline)
    print(f"chatcore_verified=1 duration_seconds={int(time.time() - started)}")


if __name__ == "__main__":
    compare()
