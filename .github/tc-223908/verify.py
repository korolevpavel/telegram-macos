import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import sample

scratch = Path(os.environ["RUNNER_TEMP"]) / "v63"
engine = Path(os.environ["TELEGRAM_ENGINE"])
build_folder = Path.cwd() / "packages/TelegramHost/.build"
subject = Path("packages/EntertainmentUI/Sources/EntertainmentUI/PickerMediaSession.swift")
fixture = Path("packages/TelegramHelpers/Sources/TelegramHelpers/OfflineAccountSeed.swift")
sources = {"base": "24d2462eff54faeffda16e8db8b7da48a61217e8", "tip": "c5f5bfdbd85eeea586dcde6723423ef6be4bda8e"}
suites = {
    "EntertainmentUI": ("EmojiCategoriesTests", "EntertainmentAppActionsTests", "LoomEmojiCatalogTests",
                        "EntertainmentHostedPageViewTests", "StickerPreviewPlacementTests",
                        "GifPickerStateTests", "PickerHitTestTests", "PickerMediaTests", "EmojiSkinToneTests",
                        "EmojiesDataLifecycleTests", "EntertainmentSectionsLifecycleTests",
                        "PanelCatalogLoadingTests", "StickerViewportTests"),
    "AppWiring": ("PageWiringTests", "SendWindowWiringTests"),
    "LoomTelegram": ("EntertainmentSidebarFlowTests",),
}
failures = []


def require(result):
    if not result:
        raise RuntimeError()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(phase):
    require(digest(fixture) == "20c57965b51c3996fcf9573570a8ab7251e29eeaa9d4fb2ce619306adbe3e1c8")
    require(subprocess.check_output(["git", "hash-object", subject]).decode().strip() == sources[phase])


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


def attempt(name, function, *args):
    print(f"stage={name} available_kib={shutil.disk_usage(scratch).free // 1024}")
    started = time.monotonic()
    try:
        result = function(*args)
    except Exception as error:
        print(f"stage={name} failure={type(error).__name__}")
        failures.append(name)
        return None
    print(f"stage={name} passed=1 elapsed_s={time.monotonic() - started:.1f}")
    return result


def checked_file(path):
    require(path.is_file() and path.resolve(strict=True) == path and path.stat().st_size > 0)
    return path


def debug_configurations():
    return ("Debug", "Debug-linux", f"Debug-linux-{os.uname().machine}")


def debug_executable(phase, log):
    workspace = Path(os.environ["GITHUB_WORKSPACE"])
    require(workspace == Path.cwd() == here.parents[1])
    require(build_folder.is_dir() and build_folder.resolve(strict=True) == build_folder)
    arch = os.uname().machine
    require(arch in ("x86_64", "aarch64"))
    native = [build_folder / (arch + suffix) / "debug" for suffix in ("-unknown-linux-gnu", "-linux-gnu")]
    swiftbuild = [build_folder / "out/Products" / name for name in debug_configurations()]
    choices = [folder / "Telegram" for folder in native + swiftbuild]
    matches = [path for path in choices if path.exists() or path.is_symlink()]
    print(f"phase={phase} debug_candidates={len(matches)}")
    require(len(matches) == 1)
    program = checked_file(matches[0])
    require(os.access(program, os.X_OK))
    with program.open("rb") as stream:
        require(stream.read(4) == b"\x7fELF")
    with log.open("rb") as stream:
        announced = any(line.strip() == os.fsencode(program) for line in stream)
    print(f"phase={phase} swiftbuild={int(program.parent in swiftbuild)} printed_program={int(announced)}")
    require(announced)
    info = plistlib.loads(checked_file(program.with_name("Info.plist")).read_bytes())
    require(info.get("SOURCE") == "DEBUG" and info.get("CFBundleVersion") and info.get("CFBundleShortVersionString"))
    print(f"phase={phase} debug_plist=1")
    return program


def object_fingerprint(phase, program):
    package, module = subject.parts[1], subject.parent.name
    source = str(subject.absolute())
    if program.parent.name == "debug":
        folders = [program.parent / (module + ".build")]
    else:
        project = build_folder / "out/Intermediates.noindex" / (package + ".build")
        folders = [project / config / (module + suffix) / "Objects-normal" / os.uname().machine
                   for config in debug_configurations() for suffix in ("-t.build", ".build")]
    mapped, direct, whole = set(), set(), set()
    present = 0
    for folder in folders:
        if not folder.is_dir():
            continue
        require(folder.resolve(strict=True) == folder)
        present += 1
        listed = False
        for name in (module + "-OutputFileMap.json", "output-file-map.json"):
            index = folder / name
            if not index.is_file():
                continue
            table = json.loads(checked_file(index).read_bytes())
            if source not in table:
                continue
            listed = True
            obj = table[source].get("object")
            if obj:
                path = folder / obj
                require(path.parent == folder and path.suffix == ".o")
                if path.exists():
                    mapped.add(path)
        for name in (subject.name + ".o", subject.stem + ".o"):
            if (folder / name).is_file():
                direct.add(folder / name)
        for name in (module + ".SwiftFileList", "sources"):
            index = folder / name
            if index.is_file() and source in checked_file(index).read_text().splitlines():
                listed = True
        if listed:
            for path in (folder / (module + ".o"), program.parent / (module + ".o")):
                if path.is_file():
                    whole.add(path)
    print(f"phase={phase} object_folders={present} mapped={len(mapped)} direct={len(direct)} module={len(whole)}")
    for kind, choices in (("mapped", mapped), ("direct", direct), ("module", whole)):
        if choices:
            require(len(choices) == 1)
            path = checked_file(next(iter(choices)))
            value = digest(path)
            print(f"phase={phase} object_kind={kind} object_sha256={value}")
            return path, value
    raise FileNotFoundError()


def build(phase):
    validate(phase)
    log = scratch / f"{phase}.log"
    with log.open("wb") as stream:
        code = subprocess.call(["python3", "-B", "packages/TelegramHost/build.py", "--engine", engine,
                                "--configuration", "debug", "--jobs", "4"],
                               stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
    print(f"phase={phase} build_exit={code}")
    if code:
        diagnose(log)
        raise RuntimeError()
    program = debug_executable(phase, log)
    artifact = digest(program)
    print(f"phase={phase} executable_sha256={artifact}")
    validate(phase)
    return program, artifact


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


def session(phase, program, name):
    stage = f"stress-{phase}-{name}"
    with tempfile.TemporaryDirectory(dir=scratch, prefix=stage + "-") as temporary:
        folder = Path(temporary)
        code = isolated(folder, stage, "180s", ["/usr/bin/python3", "-IBu", here / "live.py", program, folder, name])
        checks = []
        exits = []
        expected = sample.checks[name]
        for line in (folder / "process.log").read_text(errors="replace").splitlines():
            if line.startswith("waiting=") and line[8:] in expected:
                print(f"stage={stage} {line}")
            match = re.fullmatch(r"matched=([a-z0-9-]+) visible_ids=([1-9]\d{0,6})", line)
            if match and match[1] in expected:
                checks.append(match[1])
                print(f"stage={stage} {line}")
            if re.fullmatch(r"inspector=(?:exited|inspector-timeout|missing-file|missing-target|invalid-state) visible_ids=\d{1,7} mask=[0-9a-f]{1,16}", line):
                print(f"stage={stage} {line}")
            if re.fullmatch(r"telegram_exit=-?\d{1,3}", line):
                exits.append(int(line.split("=")[1]))
                print(f"stage={stage} {line}")
        require(code == 0 and tuple(checks) == expected and exits in ([0], [-15]))


def tests(phase, package, classes, deadline):
    if deadline - time.time() < 15:
        raise TimeoutError()
    require(shutil.disk_usage(scratch).free > 0)
    stage = f"{phase}-{package}"
    with tempfile.TemporaryDirectory(dir=scratch, prefix=stage + "-") as temporary:
        return package_tests(stage, Path(temporary), package, classes, deadline)


def package_tests(stage, folder, package, classes, deadline):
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
    if package != "EntertainmentUI":
        command += ["--filter", "|".join(classes)]
    duration = min(2700, int(deadline - time.time()))
    if duration < 10:
        raise TimeoutError()
    code = isolated(folder, stage, f"{duration}s", command)
    log = folder / "process.log"
    if code:
        diagnose(log)
    text = log.read_text(errors="replace")
    matches = re.findall(r"Test Case '(?:\w+\.)?(\w+\.test\w+)' (started|passed|failed|skipped)", text)
    started = sorted(name for name, state in matches if state == "started")
    passed = sorted(name for name, state in matches if state == "passed")
    failed = sorted(name for name, state in matches if state in ("failed", "skipped"))
    print(f"stage={stage} expected={len(expected)} started={len(started)} passed={len(passed)} failed_or_skipped={len(failed)}")
    for name in sorted(expected.intersection(failed))[:10]:
        print(f"stage={stage} failed_or_skipped_case={name}")
    require(code == 0 and not failed and started == passed == sorted(expected))
    return passed


def release_build_if_needed(folder):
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
    objects = {}
    counts = {}
    patch = scratch / "change.patch"
    verified = digest(patch)
    deadline = int((scratch / "started").read_text()) + 225 * 60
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
        result = attempt(f"{phase}-build", build, phase)
        if result is None:
            print(f"phase={phase} sample_unavailable=1")
        else:
            artifacts[phase] = result
            program, checksum = result
            objects[phase] = attempt(f"{phase}-object", object_fingerprint, phase, program)
            for name in sample.sessions:
                attempt(f"{phase}-{name}", session, phase, program, name)
            require(digest(checked_file(program)) == checksum)
        validate(phase)

    def changed(values):
        before, after = values.get("base"), values.get("tip")
        return bool(before and after and before[0] == after[0] and before[1] != after[1])

    program_changed, object_changed = changed(artifacts), changed(objects)
    print(f"executable_changed={int(program_changed)} object_changed={int(object_changed)}")
    if len(artifacts) == 2 and new_build and artifacts["base"][0] == artifacts["tip"][0]:
        product = artifacts["base"][0].relative_to(build_folder).parts[0]
        attempt("disk", release_build_if_needed, build_folder / product)
    remaining = 2 * len(suites)
    for phase in ("tip", "base"):
        if phase == "base":
            apply("tip", "base", "--reverse")
        validate(phase)
        counts[phase] = {}
        for name, classes in suites.items():
            remaining -= 1
            counts[phase][name] = attempt(f"{phase}-{name}", tests, phase, name, classes, deadline - remaining * 120)
        validate(phase)
    equal = counts["base"] == counts["tip"] and all(counts["base"].values())
    print(f"same_complete_test_set={int(equal)} failed_stages={len(failures)}")
    require(program_changed and object_changed and equal and not failures)


if __name__ == "__main__":
    compare()
