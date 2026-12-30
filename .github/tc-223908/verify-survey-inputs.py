import json
import os
import platform
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

BEFORE = "27a370b30b767b84fc8eae9610c28782e0706c5e"
AFTER = "21580d37fcdb1ce86f593677f11a4b1702316001"
HOST = "packages/TelegramHost"
PAGES = ("settings.selectcolor", "settings.selectcolor.parent", "share.modal")
COLOR = "packages/SettingsUI/Sources/SettingsUI/Loom"
SCREENS = {
    f"{COLOR}/settings.selectcolor.loom": "1003c23a85c7961cc290515ec8c7f7055e611dc8",
    f"{COLOR}/settings.selectcolor.parent.loom": "5ff04b8503ab53a83a3dc0b78286432557463428",
    "packages/FeatureScreensUI/Sources/FeatureScreensUI/Loom/share.modal.loom": "aade505d8c70caf62932e3d2b2b72d9acb4424b8",
}
COMMON = {
    f"{HOST}/test_pages_terminal.py": "cd3829b97d4a47dc95614857ff9fa1b0b89d3ee3",
    "packages/LoomTelegram/Sources/LoomTelegram/Resources/TelegramLibraries.json": "1d794c389f649f496463960db3cd78ced2b52a2d",
}
VERSIONS = {
    BEFORE: ("8f80ea988dcae96295fb9f750c39c2419daaf793", "a9e37c8648495ddc58d90b2f4c67ed95475a6d0e", 126),
    AFTER: ("32ad3131e5fae9f54483d5b3ae99a5b312714ff3", "e7ad33c587a73c5e3b95c29715be199e9e1e421a", 128),
}


def require(condition):
    if not condition:
        raise ValueError()


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True, timeout=20).stdout


def restore(root, commit):
    script, tests, _ = VERSIONS[commit]
    files = SCREENS | COMMON | {f"{HOST}/pages.py": script, f"{HOST}/test_pages.py": tests}
    for path, digest in files.items():
        name = f"{commit}:{path}"
        require(git("rev-parse", "--verify", name).decode().strip() == digest)
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(git("cat-file", "blob", digest))
    documents = runpy.run_path(str(root / HOST / "pages.py"))["documents"]()
    require(documents == {Path(path).stem: root / path for path in SCREENS})
    headers = []
    for name in PAGES:
        source = documents[name].read_text(encoding="utf-8")
        requires = re.findall(r"^requires (.+)$", source, re.M)
        require(requires == ["account"])
        headers.append({"id": name, "requires": requires})
    registry = root / "Survey.resources/Loom/screens.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps(headers), encoding="utf-8")


def record(args):
    themes = [theme for theme in ("day", "night") if "--" + theme in args]
    require(len(themes) == 1 and "--press-pages" not in args)
    data = Path(args[args.index("--pages") + 1]).read_bytes()
    with Path(__file__).with_name(themes[0]).open("xb") as file:
        file.write(data)
    print('page-ready {"actions":[],"unavailable":[]}', file=sys.stderr)
    for line in data.splitlines():
        name = json.loads(line)["id"]
        print("page-opens", name, file=sys.stderr)
        print('page-shown {"kinds":{"text":1},"count":1,"texts":["fixture"]}', file=sys.stderr)
        print("page-closed", name, file=sys.stderr)
    print("page-end", file=sys.stderr, flush=True)


def check_requests(root, commit, report):
    expected = []
    for name in PAGES:
        request = {"id": name, "state": dict.fromkeys(("peerId", "fromPeerId", "recipient"), 7770002)}
        if commit == AFTER and name == "settings.selectcolor.parent":
            request["peer"] = 7770001
        if commit == AFTER and name == "share.modal":
            request["state"]["link"] = "https://example.org/album"
        expected.append(request)
    for theme in ("day", "night"):
        requests = [json.loads(line) for line in (root / theme).read_bytes().splitlines()]
        require(json.dumps(requests, sort_keys=True) == json.dumps(expected, sort_keys=True))
    lines = report.splitlines()
    require(lines[0].startswith("3 pages, by day and night: 3 opened, 0 not opened, 0 crashed, 0 hung."))
    require(sum(line.startswith("3 pages, by ") for line in lines) == 1)
    rows = [line for line in lines if line.startswith("| `")]
    require(rows == [f"| `{name}` | yes | one text: “fixture” |  |  |  |  |" for name in PAGES])


def verify(commit, label):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        restore(root, commit)
        env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"}}
        env.update(dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR"), str(root)))
        env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        host = root / HOST

        def run(*args):
            return subprocess.run([sys.executable, "-B", *args], cwd=host, env=env, capture_output=True, check=True, timeout=200)

        suite = run("-m", "unittest", "test_pages", "test_pages_terminal")
        counts = re.findall(rb"^Ran (\d+) tests in ", suite.stderr, re.M)
        count = VERSIONS[commit][2]
        require(counts == [str(count).encode()] and suite.stderr.splitlines()[-1] == b"OK")
        print(f"{label} blobs=7 headers=3 tests={count}", flush=True)

        fixture, driver, status = root / "record.py", root / "driver.py", root / "status"
        fixture.write_bytes(Path(__file__).read_bytes())
        driver.write_text(runpy.run_path(str(host / "test_pages_terminal.py"))["DRIVER"], encoding="utf-8")
        env.update(PAGE_TEST_FIXTURE=str(fixture), PAGE_TEST_STATUS=str(status))
        survey = run(driver, host / "pages.py", "--program", fixture, "--only", *PAGES, "--jobs", "1", "--fail-on-crash-or-hang")
        exits = [json.loads(line)[1] for line in status.read_bytes().splitlines()]
        require(len(exits) >= 2 and all(code == 0 for code in exits))
        check_requests(root, commit, survey.stdout.decode("utf-8"))
        print(f"{label} themes=2 recorded=6 folded=3", flush=True)


if __name__ == "__main__":
    if "--pages" in sys.argv:
        record(sys.argv[1:])
    else:
        try:
            require(sys.maxsize > 2**32 and (platform.machine().lower() in {"amd64", "x86_64"} or sys.platform == "darwin"))
            require(git("rev-parse", "HEAD^", "HEAD^^").decode().splitlines() == [AFTER, BEFORE])
            verify(BEFORE, "before")
            verify(AFTER, "after")
        except Exception:
            sys.exit("Survey input verification failed")
