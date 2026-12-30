import hashlib
import os
from pathlib import Path
import plistlib
import re
import subprocess

host = Path("packages/TelegramHost")
build = host / ".build"
configurations = ("Debug", "Debug-linux", "Debug-linux-x86_64")
tests = host / "Tests/TelegramTests"
reviews = tests / "AccountPagesTests.swift"
cases = {
    "downloads": "testTheDownloadsPageListsTheFilesFindsOneRemovesItAndClearsTheList",
    "reviews": "testTheChatListShowsAPendingSessionReviewAndRemovesItWhenCleared",
}
review_hash = "ad20d50bc436db4a7cde2dfffd812ea8f6817f3ee5a2e84108ee38433dc099a4"
extra_hash = "2efd32cfcd94fe69841854a70767e75e9379b6a28f42f6cbd13bf563835b35ab"
seed = "testSeedLiveDownloads"
confirmed = "testTheDownloadsPageAfterConfirmingDeletion"
module = "TelegramTests.AccountPagesTests/"


def require(ok):
    if not ok:
        raise RuntimeError()


def debug_layouts():
    root = Path.cwd() / build
    require(Path(os.environ["GITHUB_WORKSPACE"]) == Path.cwd() == Path(__file__).resolve().parents[2])
    require(root.resolve() == root and os.uname().machine == "x86_64")
    return {
        "native": root / "x86_64-unknown-linux-gnu/debug",
        "native-linux": root / "x86_64-linux-gnu/debug",
        **{config: root / "out/Products" / config for config in configurations},
    }


def debug_info(info):
    require(info.is_file() and info.resolve(strict=True) == info)
    data = plistlib.loads(info.read_bytes())
    require(data.get("SOURCE") == "DEBUG" and data.get("CFBundleVersion") and data.get("CFBundleShortVersionString"))


def debug_executable(stage, name):
    require(name in ("Telegram", "TelegramHostPackageTests.xctest"))
    layouts = debug_layouts()
    matches = [(layout, directory / name) for layout, directory in layouts.items()
               if (directory / name).exists() or (directory / name).is_symlink()]
    print(f"stage={stage} debug_candidates={len(matches)}")
    require(len(matches) == 1)
    layout, binary = matches[0]
    require(binary.is_file() and binary.resolve(strict=True) == binary and os.access(binary, os.X_OK))
    with binary.open("rb") as stream:
        require(stream.read(4) == b"\x7fELF")
    debug_info(binary.parent / "Info.plist")
    print(f"stage={stage} layout={layout} source=DEBUG")
    return binary


def verified(path, expected):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected)
    return data


def options(location):
    return ["--package-path", location, "--scratch-path", build.resolve(), "--manifest-cache", "none",
            "--configuration", "debug", "--jobs", "4", "-Xswiftc", "-DDEBUG", "-Xswiftc", "-use-ld=lld",
            "-Xlinker", "-z", "-Xlinker", "nostart-stop-gc", "-Xlinker", "-lfreetype", "-Xlinker", "-lfontconfig"]


def test_cases(text):
    return re.findall(r"^Test Case '(?:\w+\.)?(\w+\.test\w+)' (started|passed|failed|skipped)\b", text, re.M)


def run(phase, execute, attempt, report, patch, live):
    original = verified(reviews, review_hash)
    for method in cases.values():
        require(original.decode().count(f"func {method}() throws") == 1)
    for directory in debug_layouts().values():
        if (directory / "Info.plist").is_file():
            debug_info(directory / "Info.plist")

    def build_tests(stage, limit):
        code, _ = execute(stage, limit, ["swift", "build", "--build-tests", *options(host)])
        print(f"phase={phase} stage={stage} compile_exit={code}")
        require(code == 0)
        return True

    def discover(stage, diagnostic):
        binary = debug_executable(phase + "-" + stage, "TelegramHostPackageTests.xctest")
        code, text = execute(stage, "2m", [binary, "--list-tests"])
        require(code == 0)
        names = [entry.strip() for entry in text.splitlines()]
        require(all(names.count(module + case) == 1 for case in cases.values()))
        require(all(names.count(module + case) == int(diagnostic) for case in (confirmed, seed)))
        print(f"phase={phase} stage={stage} discovered_required=2 diagnostic_methods={2 * int(diagnostic)}")
        return binary

    def focused(binary, key, case):
        code, text = execute("host-" + key, "5m", [binary, module + case])
        return report("AccountPagesTests-" + key, code, text, {"AccountPagesTests." + case}, exact=True)

    def full():
        verified(reviews, review_hash)
        code, text = execute("host-all", "20m", ["swift", "test", "--skip-build", *options(host)])
        return report("TelegramHost", code, text, {"AccountPagesTests." + case for case in cases.values()})

    result = {}
    if attempt(phase + "-host-build", build_tests, "host-build", "35m"):
        binary = attempt(phase + "-host-discovery", discover, "host-discovery", False)
        if binary:
            for key, case in cases.items():
                result[key] = attempt(phase + "-host-" + key, focused, binary, key, case)
        result["host-all"] = attempt(phase + "-host-all", full)
    for key in (*cases, "host-all"):
        print(f"phase={phase} standard={key} attempted={int(key in result)} passed={int(bool(result.get(key)))}")

    verified(reviews, review_hash)
    verified(patch, "04797895ce47a641b7b4864a8f299543a75d984216831b991acd2c2e345aa0bc")
    subprocess.run(["git", "apply", "--check", patch], check=True)
    subprocess.run(["git", "apply", patch], check=True)
    try:
        verified(reviews, extra_hash)
        built = attempt(phase + "-supplemental-build", build_tests, "supplemental-build", "20m")
        extra = built and attempt(phase + "-supplemental-discovery", discover, "supplemental-discovery", True)
        if extra:
            result["confirmed"] = attempt(phase + "-host-confirmed", focused, extra, "confirmed", confirmed)
            result["downloads-live"] = attempt(phase + "-downloads-live", live, extra)
        verified(reviews, extra_hash)
    finally:
        reviews.write_bytes(original)
        verified(reviews, review_hash)
    for key in ("confirmed", "downloads-live"):
        print(f"phase={phase} diagnostic={key} attempted={int(key in result)} passed={int(bool(result.get(key)))}")
    require(set(result) == {"host-all", *cases, "confirmed", "downloads-live"} and all(result.values()))
    return result
