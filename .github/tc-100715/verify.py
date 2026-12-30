import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import host
import sample

scratch = Path(os.environ["RUNNER_TEMP"]) / "v64"
engine = Path(os.environ["TELEGRAM_ENGINE"])
revisions = {"base": "45069a641b603dad204cc31fc6ed7b1137310f75", "tip": "ed6a86665bff7d965f224f2c2c8e5efcfd6d3933"}
subjects = [Path("packages/ChatListUI/Sources/ChatListUI") / (name + ".swift") for name in
            ("ChatListFeed", "ChatListRowItem", "DownloadsControl", "DownloadsEngine", "PeersListController")]
subjects.append(Path("packages/TelegramCoreBackend/Sources/TelegramEngineBackend/TelegramEngine+LoomReads.swift"))
fixture = Path("packages/TelegramHelpers/Sources/TelegramHelpers/OfflineAccountSeed.swift")
suites = {
    "ChatListUI": ("ChatListControllerPipelineTests", "ChatListLoomRowsTests", "ChatListMediaPreviewNameTests",
                   "ChatListRowLoomMenuTests", "ChatListSearchScopeTests", "SearchPeerContextMenuTests"),
    "TelegramCoreBackend": ("LoomEngineHooksTests", "LoomTelegramReadModelsTests", "PeerScreensTests"),
    "AppWiring": ("PageWiringTests", "SendWindowWiringTests"),
}
outcomes = {"base": {}, "tip": {}}
failures = []
test_binaries = {"base": {}, "tip": {}}


def require(result):
    if not result:
        raise RuntimeError()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(phase, expected_test=host.review_hash):
    require(digest(fixture) == "d6e1d845ed23b81506ee6d9503bf36f57b39eab6cd87917cd9cf9acd016c30f7")
    require(digest(host.reviews) == expected_test)
    files = subjects + [Path("tools/lint-swift-size.baseline.json")]
    expected = subprocess.check_output(["git", "rev-parse", *(f"{revisions[phase]}:{file}" for file in files)])
    actual = subprocess.check_output(["git", "hash-object", *files])
    require(len(expected.splitlines()) == len(files) and expected == actual)


def diagnose(log):
    tracked = set(subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"))
    kinds = {"no such module": "missing-module", "cannot find": "missing-symbol",
             "has no member": "missing-member", "does not conform": "conformance",
             "cannot convert": "type", "must be exhaustive": "switch",
             "undefined reference": "link", "no space left": "disk", "signal 9": "killed",
             "error while loading shared libraries": "loader", "no tests found": "empty-suite"}
    reported = set()
    fallback = "unknown"
    with log.open(errors="replace") as stream:
        for line in stream:
            kind = next((name for token, name in kinds.items() if token in line.lower()), None)
            if kind:
                fallback = kind
            error = re.match(r"^([a-zA-Z0-9_./+-]+):([0-9]{1,8}):[0-9]+: (?:fatal )?error:", line)
            if error:
                path = os.path.relpath(error[1])
                if path in tracked and path.endswith((".swift", ".rs", ".c", ".cpp", ".h")):
                    reported.add((path, int(error[2]), kind or "compiler"))
                    if len(reported) == 10:
                        break
    for path, number, kind in sorted(reported):
        print(f"source={path} line={number} kind={kind}")
    if not reported:
        print(f"kind={fallback}")
    return sorted(reported) or [fallback]


def attempt(name, function, *args):
    print(f"stage={name} available_kib={shutil.disk_usage(scratch).free // 1024}")
    started = time.monotonic()
    try:
        result = function(*args)
    except Exception as error:
        print(f"stage={name} failure={type(error).__name__} elapsed_s={time.monotonic() - started:.1f}")
        failures.append(name)
        return None
    print(f"stage={name} passed=1 elapsed_s={time.monotonic() - started:.1f}")
    return result


def seconds_left(deadline, limit):
    seconds = min(limit, int(deadline - time.monotonic()))
    if seconds < 10:
        raise TimeoutError()
    return seconds


def build(phase, deadline):
    validate(phase)
    incremental = phase == "tip" and outcomes["base"].get("app-build", (1,))[0] == 0
    minimum = (15 if incremental else 95) * 60
    if deadline - time.monotonic() < minimum:
        raise TimeoutError()
    log = scratch / f"{phase}.log"
    with log.open("wb") as stream:
        seconds = seconds_left(deadline, 120 * 60)
        print(f"phase={phase} build_limit_s={seconds}")
        code = subprocess.call(["timeout", "--kill-after=10s", f"{seconds}s", "python3", "-B", "packages/TelegramHost/build.py", "--engine", engine,
                                "--configuration", "debug", "--jobs", "4"],
                               stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
    print(f"phase={phase} build_exit={code}")
    outcomes[phase]["app-build"] = (code, diagnose(log) if code else [])
    if code:
        raise RuntimeError()
    program = host.debug_executable(phase + "-build", "Telegram")
    with log.open("rb") as stream:
        announced = any(line.rstrip(b"\r\n") == os.fsencode(program) for line in stream)
    print(f"phase={phase} executable_announced={int(announced)}")
    require(announced)
    fingerprint = digest(program)
    print(f"phase={phase} executable_sha256={fingerprint}")
    validate(phase)
    return program, fingerprint


def objects(phase, program):
    maps = {}
    paths = []
    for source in subjects:
        module = source.parent.name
        if module not in maps:
            if program.parent.name == "debug":
                candidates = [program.parent / (module + ".build") / "output-file-map.json"]
            else:
                project = host.build.resolve(strict=True) / "out/Intermediates.noindex" / (source.parts[1] + ".build")
                candidates = [project / config / (module + suffix) / "Objects-normal/x86_64" / (module + "-OutputFileMap.json")
                              for config in host.configurations for suffix in ("-t.build", ".build")]
            files = [file for file in candidates if file.is_file() and file.resolve(strict=True) == file]
            print(f"phase={phase} module={module} output_maps={len(files)}")
            require(len(files) == 1)
            maps[module] = files[0].parent, json.loads(files[0].read_bytes())
        directory, entries = maps[module]
        obj = directory / entries[str(source.resolve(strict=True))]["object"]
        require(obj.parent == directory and obj.suffix == ".o" and obj.resolve(strict=True) == obj)
        require(obj.is_file() and obj.stat().st_size > 0)
        paths.append(obj)
    require(len(set(paths)) == len(subjects) == 6)
    hashes = tuple(digest(path) for path in paths)
    for index, value in enumerate(hashes):
        print(f"phase={phase} source_index={index} object_sha256={value}")
    return hashes


def isolated(folder, stage, duration, command):
    with (folder / "process.log").open("wb") as stream:
        code = subprocess.call(["bash", here / "isolated.sh", folder, stage, duration, *command],
                               stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
    with (folder / "process.log").open(errors="replace") as stream:
        status = next((line.strip() for line in stream if line.strip() in ("isolation=ready", "isolation=missing-file")),
                      "isolation=unverified")
    print(f"stage={stage} {status} process={code}")
    require(status == "isolation=ready")
    return code


def session(phase, program, name, deadline, seed=None):
    require((name == "downloads") == (seed is not None))
    stage = f"stress-{phase}-{name}"
    with tempfile.TemporaryDirectory(dir=scratch, prefix=stage + "-") as temporary:
        folder = Path(temporary)
        seconds = seconds_left(deadline, 310 if seed else 180)
        command = ["/usr/bin/python3", "-IBu", here / "live.py", program, folder, name]
        if seed:
            command.append(seed)
        code = isolated(folder, stage, f"{seconds}s", command)
        seeded = []
        checks = []
        states = []
        exits = []
        expected = sample.checks[name]
        for line in (folder / "process.log").read_text(errors="replace").splitlines():
            if re.fullmatch(r"seed_exit=-?\d{1,3} exact=[01] marked=[01]", line):
                print(f"stage={stage} {line}")
                seeded.append(line)
            if line.startswith("waiting=") and line[8:] in expected:
                print(f"stage={stage} {line}")
            match = re.fullmatch(r"matched=([a-z0-9-]+) visible_ids=([1-9]\d{0,6})", line)
            if match and match[1] in expected:
                checks.append(match[1])
                print(f"stage={stage} {line}")
            if re.fullmatch(r"inspector=(?:exited|inspector-timeout|missing-file|missing-target|invalid-state) visible_ids=\d{1,7} mask=[0-9a-f]{1,16}", line):
                print(f"stage={stage} {line}")
            if line in ("unmatched_state=offline-pending", "unmatched_state=empty"):
                states.append(line)
                print(f"stage={stage} {line}")
            if re.fullmatch(r"telegram_exit=-?\d{1,3}", line):
                exits.append(int(line.split("=")[1]))
                print(f"stage={stage} {line}")
        require(code == 0 and tuple(checks) == expected and exits in ([0], [-15]))
        require(len(states) == int(name == "unmatched"))
        require(seeded == (["seed_exit=0 exact=1 marked=1"] if seed else []))
        return tuple(checks + states)


def execute(phase, deadline, stage, limit, command):
    operation = stage
    stage = phase + "-" + stage
    seconds = seconds_left(deadline, int(limit.removesuffix("m")) * 60)
    print(f"stage={stage} limit_s={seconds}")
    with tempfile.TemporaryDirectory(dir=scratch, prefix=stage + "-") as temporary:
        folder = Path(temporary)
        code = isolated(folder, stage, f"{seconds}s", command)
        log = folder / "process.log"
        outcome = (code, diagnose(log) if code else [])
        if operation in ("host-build", "supplemental-build"):
            outcomes[phase][operation] = outcome
        text = log.read_text(errors="replace")
        compiled = sum(text.count(token) for token in ("Compiling ", "SwiftCompile ", "CompileC "))
        linked = sum(text.count(token) for token in ("Linking ", "Ld "))
        print(f"stage={stage} compile_markers={compiled} link_markers={linked} error_markers={text.count('error:')}")
        return code, text


def report(phase, suite, code, text, expected, exact=False):
    stage = phase + "-" + suite
    matches = host.test_cases(text)
    started = sorted(name for name, state in matches if state == "started")
    passed = sorted(name for name, state in matches if state == "passed")
    failed = sorted(name for name, state in matches if state == "failed")
    skipped = sorted(name for name, state in matches if state == "skipped")
    nonpassing = sorted(set(started) - set(passed))
    missing = expected - set(started)
    print(f"stage={stage} started={len(started)} passed={len(passed)} failed={len(failed)} skipped={len(skipped)} missing_required={len(missing)}")
    location = "TelegramHost" if suite.startswith("AccountPagesTests-") else suite
    sources = [path for path in (Path("packages") / location / "Tests").rglob("*.swift")
               if not path.is_symlink() and path.is_file()]
    known = {name for path in sources for name in re.findall(r"\bfunc (test[A-Za-z0-9_]+)\(", path.read_text())}
    known_types = {name for path in sources for name in re.findall(r"\bclass ([A-Za-z0-9_]+)", path.read_text())}
    for case in sorted(set(nonpassing + failed + skipped)):
        owner, method = case.split(".")
        if owner in known_types and method in known:
            print(f"stage={stage} incomplete_case={case}")
    if exact:
        for case in expected:
            print(f"stage={stage} target={case} started={started.count(case)} passed={passed.count(case)}")
    sites = sorted(set(re.findall(r"(\w+Tests\.swift):([0-9]{1,6}): error:", text)))
    names = {path.name for path in sources}
    for source, line in sites[:40]:
        if source in names:
            print(f"stage={stage} test_source={source} line={line}")
    outcomes[phase][suite] = (code, started, passed, failed, skipped, sites)
    require(expected and not missing and not failed and not skipped and code == 0 and started == passed)
    require(all(started.count(case) == 1 for case in expected))
    if exact:
        require(started == sorted(expected) and sum(line.startswith("Test Case '") for line in text.splitlines()) == len(matches))
    return passed


def host_tests(phase, deadline, app):
    def invoke(stage, limit, command):
        reserve = {"host-all": 28, "supplemental-build": 12, "host-confirmed": 6}.get(stage, 0)
        if stage in ("host-discovery", "supplemental-discovery"):
            fingerprint = digest(command[0])
            print(f"phase={phase} stage={stage} xctest_sha256={fingerprint}")
            test_binaries[phase][stage] = fingerprint
        remaining = max(0, deadline - time.monotonic())
        end = deadline - min(reserve * 60, remaining * 0.75)
        return execute(phase, end, stage, limit, command)

    def verify(suite, code, text, expected, exact=False):
        return report(phase, suite, code, text, expected, exact)

    def live(binary):
        require(app)
        program, fingerprint = app
        validate(phase, host.extra_hash)
        if not program.is_file() or digest(program) != fingerprint:
            program = saved
            print(f"phase={phase} live_uses_original_copy=1")
        require(program and program.resolve(strict=True) == program and os.access(program, os.X_OK))
        host.debug_info(program.parent / "Info.plist")
        require(digest(program) == fingerprint)
        print(f"phase={phase} same_telegram_for_downloads=1")
        result = session(phase, program, "downloads", deadline, binary)
        require(digest(program) == fingerprint)
        outcomes[phase]["downloads-live"] = result
        return result

    with tempfile.TemporaryDirectory(dir=scratch, prefix=phase + "-original-") as directory:
        saved = None
        if app:
            program, fingerprint = app
            try:
                copy = shutil.copytree(program.parent, Path(directory) / "products", symlinks=True) / "Telegram"
                require(digest(copy) == fingerprint)
                saved = copy
            except OSError:
                print(f"phase={phase} original_copy_unavailable=1")
        return host.run(phase, invoke, attempt, verify, scratch / "downloads.patch", live)


def tests(phase, package, classes, deadline):
    location = Path("packages") / package
    expected = set()
    for suite in classes:
        source, = (location / "Tests").rglob(suite + ".swift")
        cases = re.findall(r"\bfunc (test\w+)\(\)", source.read_text())
        require(cases)
        expected.update(f"{suite}.{case}" for case in cases)
    command = ["swift", "test", "--package-path", location, "--scratch-path", scratch / "packages",
               "--manifest-cache", "none", "--configuration", "debug", "--jobs", "4",
               "-Xswiftc", "-DDEBUG", "-Xswiftc", "-use-ld=lld",
               "-Xlinker", "-z", "-Xlinker", "nostart-stop-gc", "-Xlinker", "-lfreetype", "-Xlinker", "-lfontconfig",
               "-Xlinker", "-L" + str(Path("rust/app/build").resolve()), "-Xlinker", "-lloom_bridge"]
    code, text = execute(phase, deadline, package, "40m", command)
    return report(phase, package, code, text, expected)


def product_folder(program):
    root = Path.cwd() / host.build
    require(program.name == "Telegram" and program.parent in host.debug_layouts().values())
    folder = root / program.relative_to(root).parts[0]
    require(folder.name in ("out", "x86_64-unknown-linux-gnu", "x86_64-linux-gnu"))
    return folder


def release_build_if_needed(program):
    folder = product_folder(program)
    require(Path.cwd() == Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True))
    require(folder == folder.resolve(strict=True) and folder.is_dir() and not folder.is_symlink())
    require(shutil.rmtree.avoids_symlink_attacks)
    require(not subprocess.check_output(["git", "ls-files", "--", folder]))
    used_kib = int(subprocess.check_output(["du", "-sk", folder]).split()[0])
    free_kib = shutil.disk_usage(scratch).free // 1024
    print(f"app_build_kib={used_kib} available_kib={free_kib}")
    if free_kib < used_kib:
        shutil.rmtree(folder)
        print(f"released_app_build=1 available_kib={shutil.disk_usage(scratch).free // 1024}")


def compare():
    artifacts = {}
    programs = {}
    counts = {"base": {}, "tip": {}}
    patch = scratch / "change.patch"
    verified = "ebf873de6baeed6607449a8b5c2ce27bce270e5e16aadc913ec180ea65ee1f5e"
    started = int(os.environ["VERIFY_STARTED"])
    now = time.time()
    until = min(int(os.environ["VERIFY_DEADLINE"]), started + 325 * 60)
    require(started <= now < until - 40)
    deadline = time.monotonic() + (until - now - 40)
    new_build = (scratch / "clean-package").is_file()

    def apply(before, after, *flags):
        validate(before)
        require(digest(patch) == verified)
        subprocess.run(["git", "apply", *flags, "--check", patch], check=True)
        subprocess.run(["git", "apply", *flags, patch], check=True)
        validate(after)
        print(f"verified_change={after}")

    for phase in ("base", "tip"):
        if phase == "tip":
            apply("base", "tip")
        validate(phase)
        result = attempt(f"{phase}-build", build, phase, deadline)
        if result is None:
            print(f"phase={phase} sample_unavailable=1")
        else:
            program, fingerprint = result
            programs[phase] = program
            hashes = attempt(phase + "-objects", objects, phase, program)
            if hashes:
                artifacts[phase] = (fingerprint, *hashes)
            for name in sample.sessions:
                counts[phase][name] = attempt(f"{phase}-{name}", session, phase, program, name, deadline)
        reserve = (135 if result else 180) if phase == "base" else 70
        host_end = deadline - reserve * 60
        print(f"phase={phase} host_budget_s={max(0, int(host_end - time.monotonic()))} reserve_min={reserve}")
        counts[phase]["host"] = attempt(f"{phase}-host", host_tests, phase, host_end, result)
        validate(phase)

    changed = len(artifacts) == 2 and all(a != b for a, b in zip(artifacts["base"], artifacts["tip"]))
    print(f"executable_and_six_objects_changed={int(changed)}")
    distinct = len({value for binaries in test_binaries.values() for value in binaries.values()}) == 4
    print(f"distinct_standard_and_diagnostic_binaries={int(distinct)}")
    if new_build and len(programs) == 2 and programs["base"] == programs["tip"]:
        attempt("disk", release_build_if_needed, programs["tip"])
    remaining = 2 * len(suites)
    for phase in ("tip", "base"):
        if phase == "base":
            apply("tip", "base", "--reverse")
        validate(phase)
        for name, classes in suites.items():
            remaining -= 1
            counts[phase][name] = attempt(f"{phase}-{name}", tests, phase, name, classes, deadline - remaining * 360)
        validate(phase)
    for suite in sorted(outcomes["base"].keys() | outcomes["tip"].keys()):
        same = outcomes["base"].get(suite) == outcomes["tip"].get(suite)
        print(f"suite={suite} same_exit_cases_and_failure_sites={int(same)}")
    for name in sample.sessions:
        a, b = counts["base"].get(name), counts["tip"].get(name)
        print(f"session={name} both_passed_and_matched={int(bool(a and a == b))}")
    a, b = (outcomes[phase].get("downloads-live") for phase in ("base", "tip"))
    print(f"session=downloads both_passed_and_matched={int(bool(a and a == b))}")
    expected = set(suites) | set(sample.sessions) | {"host"}
    equal = (counts["base"] == counts["tip"] and all(counts["base"].values())
             and set(counts["base"]) == expected and outcomes["base"] == outcomes["tip"])
    print(f"same_complete_test_set={int(equal)} failed_stages={len(failures)}")
    chatlist_ok = changed and distinct and equal and not failures
    print(f"v64_passed={int(chatlist_ok)}")
    require(chatlist_ok)


if __name__ == "__main__":
    compare()
