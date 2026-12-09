"""Exercise the packaged speech helper with a disposable Windows process as MW5."""

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from zipfile import ZipFile


IMAGE = "MechWarrior-Win64-Shipping.exe"
MOD = "MechWarriorC3"
START = re.compile(r"Started voice helper (\d+) for MW5 process (\d+)\.")
READY = "Local speech helper ready."
TRANSCRIPT_ENABLED = "Local transcript diagnostics enabled."

KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
KERNEL.OpenProcess.restype = wintypes.HANDLE
KERNEL.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
KERNEL.WaitForSingleObject.restype = wintypes.DWORD
KERNEL.CloseHandle.argtypes = (wintypes.HANDLE,)
KERNEL.CloseHandle.restype = wintypes.BOOL


def running(pid):
    handle = KERNEL.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return KERNEL.WaitForSingleObject(handle, 0) == 258
    finally:
        KERNEL.CloseHandle(handle)


def wait_for(condition, label, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = condition()
        if result:
            return result
        time.sleep(0.1)
    raise AssertionError(f"Timed out waiting for {label}")


def run_checks(package, work):
    work.mkdir(parents=True)
    mw5 = work / "Retail Fixture/MW5Mercs"
    appdata = work / "Local App Data"
    log = appdata / "MW5Mercs/Saved/C3Voice/lifecycle.log"
    mods = mw5 / "Mods"
    installed = mods / MOD
    shutil.copytree(package, installed, copy_function=os.link)
    correct = mw5 / "Binaries/Win64" / IMAGE
    other = work / "Wrong Game" / IMAGE
    for path in (correct, other):
        path.parent.mkdir(parents=True)
        shutil.copy2(Path(os.environ["SystemRoot"]) / "System32/ping.exe", path)
    launcher = installed / "Speech/C3.Lifecycle.exe"

    def configure(enabled):
        (mods / "modlist.json").write_text(json.dumps({"modStatus": {MOD: {"bEnabled": enabled}}}), encoding="utf-8")

    def read_log():
        return log.read_text(encoding="utf-8") if log.exists() else ""

    def start_retail(path=correct, duration=40):
        process = subprocess.Popen([str(path), "-n", str(duration), "127.0.0.1"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        fixtures.append(process)
        return process

    def start_session():
        process = subprocess.Popen([str(launcher), "game-session"], env={**os.environ, "LOCALAPPDATA": str(appdata)},
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        sessions.append(process)
        return process

    def started(game, offset):
        def observe():
            for helper, parent in START.findall(read_log()[offset:]):
                if int(parent) == game.pid:
                    return int(helper)
            return None

        pid = wait_for(observe, f"voice helper for game {game.pid}")
        wait_for(lambda: READY in read_log()[offset:], "packaged offline model readiness")
        assert game.poll() is None and running(pid)
        return pid

    fixtures = []
    sessions = []
    checks = []
    try:
        configure(True)
        decoy = start_retail(other)
        assert start_session().wait(timeout=5) == 0
        assert decoy.poll() is None and not START.search(read_log())
        checks.append("Without a matching game, the packaged session host exited and never started voice.")

        configure(False)
        game = start_retail()
        assert start_session().wait(timeout=5) == 0
        assert game.poll() is None and not START.search(read_log())
        checks.append("A running game with C3 disabled did not start voice.")
        game.terminate()
        game.wait(timeout=5)

        configure(True)
        offset = len(read_log())
        game = start_retail(duration=13)
        session = start_session()
        first = started(game, offset)
        assert TRANSCRIPT_ENABLED not in read_log()[offset:]
        assert start_session().wait(timeout=5) == 0
        assert sum(int(parent) == game.pid for _, parent in START.findall(read_log()[offset:])) == 1
        assert game.wait(timeout=18) == 0
        assert session.wait(timeout=8) == 0 and not running(first)
        assert f"Voice helper {first} stopped (0)." in read_log()
        checks.append("A game launched one helper. A repeat launch was ignored, and normal exit stopped both processes.")

        offset = len(read_log())
        assert subprocess.run([str(launcher), "diagnostics", "enable"],
                              env={**os.environ, "LOCALAPPDATA": str(appdata)}, timeout=5).returncode == 0
        game = start_retail()
        session = start_session()
        second = started(game, offset)
        assert second != first
        assert TRANSCRIPT_ENABLED in read_log()[offset:]
        game.terminate()
        game.wait(timeout=5)
        assert session.wait(timeout=8) == 0 and not running(second)
        assert f"Voice helper {second} stopped (0)." in read_log()
        checks.append("A new game started a fresh helper. Forced game exit closed both processes cleanly.")

        offset = len(read_log())
        game = start_retail()
        session = start_session()
        third = started(game, offset)
        session.kill()
        session.wait(timeout=5)
        wait_for(lambda: not running(third), "voice to exit after session host disappears", timeout=8)
        assert game.poll() is None
        checks.append("Losing the supervisor closed the helper even with the game still running.")

        offset = len(read_log())
        session = start_session()
        fourth = started(game, offset)
        configure(False)
        assert session.wait(timeout=10) == 0
        assert not running(fourth) and decoy.poll() is None and game.poll() is None
        assert f"Voice helper {fourth} stopped (0)." in read_log()
        checks.append("Disabling automatic voice closed the owned helper and left both game processes alone.")

        diagnostics = work / "Collected Logs"
        diagnostics.mkdir()
        assert subprocess.run([str(launcher), "diagnostics", "collect", str(diagnostics)],
                              env={**os.environ, "LOCALAPPDATA": str(work / "No Logs")}, timeout=5).returncode == 0
        empty, = diagnostics.glob("C3-Report-*.zip")
        with ZipFile(empty) as bundle:
            assert bundle.namelist() == ["diagnostics.txt"]
            assert b"Logs included: 0" in bundle.read("diagnostics.txt")
        checks.append("A startup failure with no C3 logs still produced a report.")
        (log.parent / "speech-intent.jsonl").write_text('{"transcript":"fixture only"}\n', encoding="utf-8")
        (log.parent / "request.json").write_text('{"snapshot":"must not be bundled"}\n', encoding="utf-8")
        (log.parent / "sample.wav").touch()
        for flags, expected in (
            ([], {"lifecycle.log", "diagnostics.txt"}),
            (["--include-transcripts"], {"lifecycle.log", "diagnostics.txt", "speech-intent.jsonl"}),
        ):
            before = set(diagnostics.glob("C3-Report-*.zip"))
            assert subprocess.run([str(launcher), "diagnostics", "collect", *flags, str(diagnostics)],
                                  env={**os.environ, "LOCALAPPDATA": str(appdata)}, timeout=5).returncode == 0
            created, = set(diagnostics.glob("C3-Report-*.zip")) - before
            with ZipFile(created) as bundle:
                assert set(bundle.namelist()) == expected
                assert bundle.testzip() is None
        assert subprocess.run([str(launcher), "diagnostics", "disable"],
                              env={**os.environ, "LOCALAPPDATA": str(appdata)}, timeout=5).returncode == 0
        assert not (log.parent / "trace-intent.enabled").exists()
        checks.append("Transcript capture was opt-in. The collector included only selected diagnostics and excluded audio and snapshots.")
    finally:
        configure(False)
        for process in sessions:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for process in fixtures:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    for check in run_checks(args.package.resolve(), args.work.resolve()):
        print(check)


if __name__ == "__main__":
    main()
