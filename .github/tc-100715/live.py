import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def require(result):
    if not result:
        raise RuntimeError()


def one(rows, name):
    hits = [row for row in rows if row.get("id") == name]
    return hits[0] if name and len(hits) == 1 else None


def visible(tree):
    rows = []
    for page, view in enumerate(tree["loom"]):
        dx, dy = view["origin"]
        for row in view["elements"]:
            require(not row.get("more"))
            if row.get("visible") is not True or row.get("offscreen"):
                continue
            x, y, w, h = row["frame"]
            x, y = x + dx, y + dy
            if w > 0 and h > 0 and 0 <= x + w / 2 < 1100 and 0 <= y + h / 2 < 760:
                rows.append(dict(row, frame=[x, y, w, h], page=page))
    return rows


class Live:
    def __init__(self, process, root):
        self.process = process
        self.root = root
        self.rows = []
        self.last_ids = set()
        self.end = time.monotonic() + 150

    def request(self, command, value="", x=0, y=0):
        self.rows = []
        step, temporary, result = (self.root / name for name in ("step", "step.tmp", "result"))
        require(self.process.poll() is None and not step.exists() and not result.exists())
        data = json.dumps([command, str(value), x, y], allow_nan=False).encode()
        require(len(data) <= 4096)
        temporary.write_bytes(data)
        temporary.replace(step)
        deadline = min(self.end, time.monotonic() + (12 if self.last_ids else 45))
        while not result.exists():
            require(self.process.poll() is None)
            if time.monotonic() >= deadline:
                raise TimeoutError()
            time.sleep(0.02)
        require(not step.exists())
        reply = result.read_bytes()
        result.unlink()
        if command == "tree":
            self.rows = visible(json.loads(reply))
            self.last_ids = {row["id"] for row in self.rows if row.get("id")}
        else:
            require(not reply)

    def wait(self, name, predicate, timeout=20):
        end = min(self.end, time.monotonic() + timeout)
        consecutive = 0
        print(f"waiting={name}", flush=True)
        while time.monotonic() < end:
            self.request("tree")
            consecutive = consecutive + 1 if self.rows and predicate(self.rows) else 0
            if consecutive == 3:
                require(self.last_ids)
                print(f"matched={name} visible_ids={len(self.last_ids)}", flush=True)
                return self.rows
            time.sleep(0.12)
        raise LookupError()

    def pointer(self, command, row, value="", nested=False):
        name = row["id"]
        require(name and not row.get("disabled"))
        if command == "press":
            require(row.get("tappable") is True)

        def target():
            if nested:
                require(name.startswith("menu.") and name[5:].isdigit() and row.get("role") == "menuItem")
                label = row["label"]
                require(label and sum(item.get("role") == "menuItem" and item.get("label") == label
                                      for item in self.rows) == 1)
                return one([item for item in self.rows if item["page"] == row["page"]], name)
            return one(self.rows, name)

        require(target() is row)
        self.request("tree")
        latest = target()
        require(latest and all(latest.get(k) == row.get(k) for k in ("frame", "role", "label", "disabled", "tappable")))
        x, y, width, height = latest["frame"]
        self.request(command, value, x + width / 2, y + height / 2)

    def focus_search(self, rows):
        def target():
            header, editor = (one(self.rows, key) for key in ("header-search", "search-editor"))
            require(header and editor and all(row["kind"] == "media" and not row.get("disabled")
                                              for row in (header, editor)))
            x, y, w, h = header["frame"]
            ex, ey, ew, eh = editor["frame"]
            left, right = max(x, ex), min(x + w, ex + ew)
            top, bottom = max(y, ey), min(y + h, ey + eh)
            require(right - left > 20 and bottom - top > 8)
            return (left + right) / 2, (top + bottom) / 2

        require(rows is self.rows)
        x, y = target()
        self.request("tree")
        require(target() == (x, y) and 0 <= x < 1100 and 0 <= y < 760)
        self.request("press", x=x, y=y)

    def press(self, row, nested=False):
        self.pointer("press", row, nested=nested)

    def menu(self, row):
        self.pointer("menu", row)

    def hover(self, row, nested=False):
        self.pointer("hover", row, nested=nested)

    def scroll(self, row, amount):
        require(math.isfinite(amount))
        self.pointer("scroll", row, amount)

    def key(self, key):
        require(self.rows)
        self.request("key", key)

    def type(self, text):
        require(self.rows)
        self.request("type", text)


def seed_downloads(binary, folder, root):
    import host
    require(root.name in ("stress-base-downloads", "stress-tip-downloads"))
    require(folder == Path(os.environ["HOME"]).parent == Path(os.environ["TMPDIR"]).parent)
    require(binary.name == "TelegramHostPackageTests.xctest" and binary.resolve(strict=True) == binary)
    libraries = os.environ.pop("SEED_LIBRARY_PATH")
    result = subprocess.run([binary, host.module + host.seed], cwd=folder, timeout=120, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
                            env=dict(os.environ, LD_LIBRARY_PATH=libraries, TG_SEED_DOWNLOADS="1"))
    cases = host.test_cases(result.stdout)
    expected = "AccountPagesTests." + host.seed
    exact = (cases == [(expected, "started"), (expected, "passed")]
             and sum(line.startswith("Test Case '") for line in result.stdout.splitlines()) == 2)
    marked = (root / "telegram.folder").is_file()
    print(f"seed_exit={result.returncode} exact={int(exact)} marked={int(marked)}", flush=True)
    require(result.returncode == 0 and exact and marked and root.resolve(strict=True) == root)


def run(program, folder, name, binary=None):
    import sample
    profile = os.environ["TG_ISOLATED_PROFILE"]
    require(profile.startswith("stress-") and Path(profile).name == profile and os.geteuid() != 0)
    root = folder / profile
    require(not any(root.iterdir()) and not any((folder / "sample").iterdir()))
    require((name == "downloads") == (binary is not None))
    if binary:
        require(program.name == "Telegram" and program.resolve(strict=True) == program)
        seed_downloads(binary, folder, root)
    command = [program, "--root", root, "--sample", folder / "sample", "--day", *sample.sessions.get(name, []),
               "--size", "1100x760", "--scale", "1", "--shot", folder / "end.png", "--live-checks"]
    with (folder / "telegram.log").open("wb") as stream:
        process = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        live = Live(process, root)
        try:
            sample.check(name, live)
            require(process.poll() is None)
        except Exception as error:
            if process.poll() is not None:
                cause = "exited"
            elif isinstance(error, TimeoutError):
                cause = "inspector-timeout"
            elif isinstance(error, FileNotFoundError):
                cause = "missing-file"
            elif isinstance(error, LookupError):
                cause = "missing-target"
            else:
                cause = "invalid-state"
            markers = getattr(sample, "markers", ())
            mask = sum(1 << i for i, marker in enumerate(markers) if marker in live.last_ids)
            print(f"inspector={cause} visible_ids={len(live.last_ids)} mask={mask:x}", flush=True)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    raise
            print(f"telegram_exit={process.returncode}", flush=True)
        require(process.returncode in (0, -signal.SIGTERM))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.modules["live"] = sys.modules[__name__]
    require(len(sys.argv) in (4, 5))
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]) if len(sys.argv) == 5 else None)
