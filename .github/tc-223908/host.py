import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import tempfile

host = Path("packages/TelegramHost")
build = host / ".build"
configurations = ("Debug", "Debug-linux", "Debug-linux-x86_64")
tests = host / "Tests/TelegramTests"
reviews = tests / "AccountPagesTests.swift"
cases = {
    "downloads": "testTheDownloadsPageListsTheFilesFindsOneRemovesItAndClearsTheList",
    "reviews": "testTheChatListShowsAPendingSessionReviewAndRemovesItWhenCleared",
}
review_hash = "37bf363ab107ad283b2d1ae165368df0ab510b2aa95f3fda5d03cb45af9f8300"
blocking_error = re.compile(r"AccountMediaTests\.swift:182:[0-9]+: error: value of type 'LottieAnimation' has no member '(cacheKey|bufferSize)'")
helpers = {
    "AccountMediaTests": ("c47edb99ce44ac61ec2860296fb5959c1f49097b3817f1bfcaba76a7ecb7dd60", [(1, 50), (61, 70)]),
    "SeveralAccountsTests": ("cbe29b9ec59dc16c8c6d9bd2d0bd48880350d975e298078702331b3223e3af4f", [(1, 107)]),
    "StartChatWindowsTests": ("f2684c1f2d01d1807f4d51e814ce1374ffe6882131797fdf91ed96e9ec1d2584", [(1, 37)]),
    "StartScaleTests": ("a83d6165e725bf446603b6530424e3d1ca4f27572beca80f22284e0ccc52f86f", [(1, 11), (78, 78), (109, 118), (132, 132)]),
}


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
    require(name in ("Telegram", "TelegramHostPackageTests.xctest", "AccountPageChecksPackageTests.xctest"))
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


def prepare(folder):
    manifest = verified(host / "Package.swift", "a33d5a28fa88f33c6d19116df77db3af69131187053ad93ece1a7c272389dbe3")
    lines = manifest.splitlines(keepends=True)
    package = b"".join(lines[:80] + lines[83:101] + lines[106:119])
    package = package.replace(b'name: "TelegramHost"', b'name: "AccountPageChecks"')
    package = package.replace(b'name: "TelegramTests"', b'name: "PageCallerTests"')
    require(hashlib.sha256(package).hexdigest() == "a893f7959f7c5d2ad0e5d04845121117ec39774b3ad96237c0e486c564037146")
    (folder / "Package.swift").write_bytes(package)
    shutil.copytree(host / "Sources/TelegramStart", folder / "Sources/TelegramStart", symlinks=True)
    destination = folder / "Tests/PageCallerTests"
    destination.mkdir(parents=True)
    (destination / reviews.name).write_bytes(verified(reviews, review_hash))
    for name, (digest, sections) in helpers.items():
        path = tests / (name + ".swift")
        lines = verified(path, digest).splitlines(keepends=True)
        helper = b"".join(b"".join(lines[a - 1:b]) for a, b in sections)
        require(b"func test" not in helper)
        (destination / path.name).write_bytes(helper)
    print("supplemental_package=AccountPageChecks complete_AccountPagesTests=1 helper_files=4")


def options(location):
    return ["--package-path", location, "--scratch-path", build.resolve(), "--manifest-cache", "none",
            "--configuration", "debug", "--jobs", "4", "-Xswiftc", "-DDEBUG", "-Xswiftc", "-use-ld=lld",
            "-Xlinker", "-z", "-Xlinker", "nostart-stop-gc", "-Xlinker", "-lfreetype", "-Xlinker", "-lfontconfig"]


def check_manifest(folder, execute):
    code, text = execute("supplemental-manifest", "2m", ["swift", "package", "--package-path", folder,
                        "--scratch-path", build.resolve(), "--manifest-cache", "none", "dump-package"])
    require(code == 0)
    manifest, _ = json.JSONDecoder().raw_decode(text[text.index("{"):])
    require(manifest["name"] == "AccountPageChecks")
    start, caller = manifest["targets"]
    require(start["name"] == "TelegramStart" and start["type"] == "regular")
    require(caller["name"] == "PageCallerTests" and caller["type"] == "test" and not caller["exclude"])
    require(len(caller["dependencies"]) > 31)
    print("supplemental_linux_manifest=1 excluded=0")


def run(phase, execute, attempt, report):
    source = verified(reviews, review_hash).decode()
    for method in cases.values():
        require(source.count(f"func {method}() throws") == 1)
    for directory in debug_layouts().values():
        if (directory / "Info.plist").is_file():
            debug_info(directory / "Info.plist")

    def build_tests(folder, name, stage):
        code, text = execute(stage, "20m", ["swift", "build", "--build-tests", *options(folder)])
        failed = sorted(set(blocking_error.findall(text)))
        print(f"phase={phase} stage={stage} compile_exit={code} known_media_errors={len(failed)}")
        for member in failed:
            print(f"phase={phase} stage={stage} source=AccountMediaTests.swift line=182 missing_member={member}")
        return code, bool(code and failed), name + "PackageTests.xctest"

    def build_status(code):
        require(code == 0)
        return True

    def full():
        code, text = execute("host-all", "20m", ["swift", "test", "--skip-build", *options(host)])
        return report("TelegramHost", code, text, {"AccountPagesTests." + case for case in cases.values()})

    def discover(name, module):
        binary = debug_executable(phase + "-host-discovery", name)
        code, text = execute("host-discovery", "2m", [binary, "--list-tests"])
        require(code == 0)
        names = [entry.strip() for entry in text.splitlines()]
        require(all(names.count(f"{module}.AccountPagesTests/{case}") == 1 for case in cases.values()))
        print(f"phase={phase} module={module} discovered_required=2")
        return binary

    def focused(binary, module, key, case):
        code, text = execute("host-" + key, "5m", [binary, f"{module}.AccountPagesTests/{case}"])
        return report("AccountPagesTests-" + key, code, text, {"AccountPagesTests." + case}, exact=True)

    def verify(name, module):
        binary = attempt(phase + "-host-discovery", discover, name, module)
        if not binary:
            print(f"phase={phase} downloads=not-run reviews=not-run")
            return {}
        return {key: attempt(phase + "-host-" + key, focused, binary, module, key, case)
                for key, case in cases.items()}

    result = {}
    code, media_error, binary = build_tests(host, "TelegramHost", "host-build")
    attempt(phase + "-host-build", build_status, code)
    if not code:
        result["host"] = attempt(phase + "-host-all", full)
        result.update(verify(binary, "TelegramTests"))
    else:
        print(f"phase={phase} host_all=not-run reason=compile-error")
        if media_error:
            with tempfile.TemporaryDirectory(dir="packages", prefix="AccountPageChecks-") as directory:
                folder = Path(directory).resolve()
                prepare(folder)
                check_manifest(folder, execute)
                code, _, binary = build_tests(folder, "AccountPageChecks", "supplemental-build")
                attempt(phase + "-supplemental-build", build_status, code)
                if not code:
                    result.update(verify(binary, "PageCallerTests"))
    if not result:
        print(f"phase={phase} downloads=not-run reviews=not-run")
    require(set(result) == {"host", *cases} and all(result.values()))
    return result
