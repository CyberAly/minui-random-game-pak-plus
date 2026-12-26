#!/usr/bin/env python3
"""End-to-end tests for offline RetroAchievements play warning and resume-on-relaunch flow."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from test_filters import (
    REPO_ROOT,
    make_fake_list,
    make_fake_ra_helper,
    write_executable,
)

EXPECTED_WARNING = (
    "You are not connected to the internet. You will need to connect during your first launch "
    "to download the achievements list, or you won't be able to earn achievements. Play anyway?"
)
EXPECTED_WIFI_DISABLED_WARNING = (
    "Wi-Fi is disabled in NextUI Settings. NextUI will launch in offline mode and won't download "
    "achievements for this game. Enable Wi-Fi in NextUI Settings first, or play anyway?"
)


def make_fake_presenter_with_hw(bin_path: Path, state_dir: Path) -> None:
    """Fake minui-presenter that logs flags including --show-hardware-group."""
    script = f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

state_dir = Path({str(state_dir)!r})
log_file = state_dir / "presenter_log.jsonl"
actions_file = state_dir / "presenter_actions.json"

args = sys.argv[1:]
msg = ""
timeout = None
confirm_btn = None
confirm_text = None
confirm_show = False
cancel_btn = None
cancel_text = None
cancel_show = False
show_hw = False

i = 0
while i < len(args):
    a = args[i]
    if a == "--message" and i + 1 < len(args):
        msg = args[i + 1]; i += 2
    elif a == "--timeout" and i + 1 < len(args):
        timeout = args[i + 1]; i += 2
    elif a == "--confirm-button" and i + 1 < len(args):
        confirm_btn = args[i + 1]; i += 2
    elif a == "--confirm-text" and i + 1 < len(args):
        confirm_text = args[i + 1]; i += 2
    elif a == "--confirm-show":
        confirm_show = True; i += 1
    elif a == "--cancel-button" and i + 1 < len(args):
        cancel_btn = args[i + 1]; i += 2
    elif a == "--cancel-text" and i + 1 < len(args):
        cancel_text = args[i + 1]; i += 2
    elif a == "--cancel-show":
        cancel_show = True; i += 1
    elif a == "--show-hardware-group":
        show_hw = True; i += 1
    else:
        i += 1

entry = {{
    "message": msg,
    "timeout": timeout,
    "confirm_button": confirm_btn,
    "confirm_text": confirm_text,
    "confirm_show": confirm_show,
    "cancel_button": cancel_btn,
    "cancel_text": cancel_text,
    "cancel_show": cancel_show,
    "show_hardware_group": show_hw,
}}
with open(log_file, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(entry) + "\\n")

if timeout == "-1" or timeout != "0":
    sys.exit(0)

actions = json.loads(actions_file.read_text(encoding="utf-8"))
if not actions:
    sys.exit(2)
rc = actions.pop(0)
actions_file.write_text(json.dumps(actions), encoding="utf-8")
sys.exit(int(rc))
"""
    write_executable(bin_path, script)


def make_fake_curl(bin_path: Path, state_dir: Path) -> None:
    """Fake curl controlled by state_dir/online.txt ('1' => exit 0, '0' => exit 7)."""
    script = f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

state_dir = Path({str(state_dir)!r})
log_file = state_dir / "curl_log.jsonl"
online_file = state_dir / "online.txt"

with open(log_file, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{"args": sys.argv[1:]}}) + "\\n")

online = online_file.read_text(encoding="utf-8").strip() == "1" if online_file.exists() else False
sys.exit(0 if online else 7)
"""
    write_executable(bin_path, script)


def extract_title(preview_msg: str) -> str:
    for line in preview_msg.replace("\\n", "\n").splitlines():
        if line.strip():
            return line.strip()
    return ""


class OfflineSandbox:
    def __init__(
        self,
        roms_by_emu: dict[str, list[str]],
        ra_responses: dict | None = None,
        nextui: bool = True,
        ra_enabled: bool = True,
        online: bool = False,
        wifi_enabled: bool | None = True,
    ) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="offline_ra_test_"))
        self.pak_dir = self.tmpdir / "Random Game.pak"
        self.sdcard = self.tmpdir / "SDCARD"
        self.logs_dir = self.tmpdir / "logs"
        self.userdata = self.tmpdir / "userdata"
        self.state_dir = self.tmpdir / "state"
        self.resume_file = self.userdata / "Random Game" / "resume_game.txt"
        self.hidden_file = self.userdata / "Random Game" / "hidden_games.txt"
        self.settings_file = self.sdcard / ".userdata" / "shared" / "minuisettings.txt"

        for d in [self.pak_dir, self.sdcard / "Roms", self.logs_dir, self.userdata, self.state_dir]:
            d.mkdir(parents=True, exist_ok=True)

        shutil.copy2(REPO_ROOT / "launch.sh", self.pak_dir / "launch.sh")
        (self.pak_dir / "launch.sh").chmod(0o755)

        if nextui:
            self.set_wifi_enabled(wifi_enabled)

        (self.sdcard / ".userdata" / "shared" / ".minui").mkdir(parents=True, exist_ok=True)

        for emu_folder, rom_names in roms_by_emu.items():
            emu_tag = emu_folder.split("(")[-1].rstrip(")")
            emu_launch = self.sdcard / "Emus" / "tg5040" / f"{emu_tag}.pak" / "launch.sh"
            write_executable(
                emu_launch,
                f"#!/bin/sh\nprintf '%s\\n' \"$1\" > {str(self.state_dir / 'launched.txt')!r}\nexit 0\n",
            )
            rom_dir = self.sdcard / "Roms" / emu_folder
            rom_dir.mkdir(parents=True, exist_ok=True)
            for rom_name in rom_names:
                (rom_dir / rom_name).write_bytes(b"ROMDATA")

        plat_bin = self.pak_dir / "bin" / "tg5040"
        make_fake_presenter_with_hw(plat_bin / "minui-presenter", self.state_dir)
        make_fake_presenter_with_hw(plat_bin / "minui-presenter-nextui", self.state_dir)
        make_fake_list(plat_bin / "minui-list", self.state_dir)
        make_fake_list(plat_bin / "minui-list-nextui", self.state_dir)
        make_fake_curl(plat_bin / "curl", self.state_dir)
        self.set_online(online)
        self.set_ra_responses(ra_responses or {}, enabled=ra_enabled)

    def set_wifi_enabled(self, wifi_enabled: bool | None) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        if wifi_enabled is not None:
            lines.append(f"wifi={'1' if wifi_enabled else '0'}")
        lines.extend(["raEnable=1", "raAuthenticated=1", "raUsername=alice", "raToken=tok"])
        self.settings_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def set_online(self, online: bool) -> None:
        (self.state_dir / "online.txt").write_text("1" if online else "0", encoding="utf-8")

    def set_ra_responses(self, responses: dict, enabled: bool = True) -> None:
        for arch in ("arm", "arm64"):
            make_fake_ra_helper(
                self.pak_dir / "bin" / arch / "ra-helper",
                self.state_dir,
                responses,
                enabled=enabled,
            )

    def run_session(
        self,
        presenter_actions: list[int],
        list_actions: list[dict] | None = None,
        shell_cmd: list[str] | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> dict:
        for fname in ("presenter_log.jsonl", "list_log.jsonl", "ra_log.jsonl", "curl_log.jsonl", "launched.txt"):
            p = self.state_dir / fname
            if p.exists():
                p.unlink()

        (self.state_dir / "presenter_actions.json").write_text(json.dumps(presenter_actions), encoding="utf-8")
        (self.state_dir / "list_actions.json").write_text(json.dumps(list_actions or []), encoding="utf-8")

        env = os.environ.copy()
        env.update(
            {
                "PLATFORM": "tg5040",
                "SDCARD_PATH": str(self.sdcard),
                "LOGS_PATH": str(self.logs_dir),
                "USERDATA_PATH": str(self.userdata),
            }
        )
        if extra_env:
            env.update(extra_env)

        cmd = (shell_cmd or ["sh"]) + [str(self.pak_dir / "launch.sh")]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=20)

        def read_jsonl(p: Path) -> list[dict]:
            if not p.exists():
                return []
            return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

        launched = ""
        if (self.state_dir / "launched.txt").exists():
            launched = (self.state_dir / "launched.txt").read_text(encoding="utf-8").strip()

        log_text = ""
        log_path = self.logs_dir / "Random Game.txt"
        if log_path.exists():
            log_text = log_path.read_text(encoding="utf-8")

        return {
            "returncode": proc.returncode,
            "presenter_log": read_jsonl(self.state_dir / "presenter_log.jsonl"),
            "list_log": read_jsonl(self.state_dir / "list_log.jsonl"),
            "ra_log": read_jsonl(self.state_dir / "ra_log.jsonl"),
            "curl_log": read_jsonl(self.state_dir / "curl_log.jsonl"),
            "launched": launched,
            "log_text": log_text,
        }

    def cleanup(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def test_online_play_goes_straight_into_game_without_warning() -> None:
    print("=== Testing online play with offline_ready=0 skips warning and hides 'WiFi Required for RA' ===")
    env = OfflineSandbox(
        {"Game Boy Advance (GBA)": ["Metroid (USA).gba"]},
        ra_responses={
            "Metroid (USA).gba": {"status": "ok", "earned": 12, "total": 40, "pending": 0, "offline_ready": 0}
        },
        online=True,
    )
    try:
        res = env.run_session(presenter_actions=[0])
        assert res["returncode"] == 0, res["log_text"]

        interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive) == 1, f"Expected only preview (no warning), got {interactive}"
        assert "RA: 12/40" in interactive[0]["message"]
        assert "WiFi Required for RA" not in interactive[0]["message"]
        assert len(res["curl_log"]) == 1, f"Expected 1 internet connectivity check, got {res['curl_log']}"
        assert res["launched"].endswith("Metroid (USA).gba")
        assert not env.resume_file.exists()
        print("  PASS (online play skips warning & no 'WiFi Required for RA' text)")
    finally:
        env.cleanup()


def test_offline_play_shows_warning_and_a_launches_game() -> None:
    print("=== Testing offline play shows warning, ignores START, and A plays anyway ===")
    env = OfflineSandbox(
        {"Game Boy Advance (GBA)": ["Metroid (USA).gba"]},
        ra_responses={
            "Metroid (USA).gba": {"status": "ok", "earned": 12, "total": 40, "pending": 0, "offline_ready": 0}
        },
        online=False,
    )
    try:
        # Preview -> A (0) -> Warning -> START (6, ignored) -> Warning -> A (0, play anyway)
        res = env.run_session(presenter_actions=[0, 6, 0])
        assert res["returncode"] == 0, res["log_text"]

        interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive) == 3, f"Expected preview + 2 warning screens, got {interactive}"
        assert "RA: 12/40" in interactive[0]["message"]
        assert "WiFi Required for RA" not in interactive[0]["message"]
        assert "RA: Disconnected" not in interactive[0]["message"]

        warning = interactive[1]
        assert warning["message"] == EXPECTED_WARNING, f"Unexpected warning: {warning['message']!r}"
        assert warning["confirm_button"] == "A"
        assert warning["confirm_text"] == "PLAY"
        assert warning["confirm_show"] is True
        assert warning["cancel_button"] == "B"
        assert warning["cancel_text"] == "EXIT"
        assert warning["cancel_show"] is True
        assert warning["show_hardware_group"] is True

        assert res["launched"].endswith("Metroid (USA).gba")
        assert not env.resume_file.exists()
        print("  PASS (offline warning, START ignored, A launches game)")
    finally:
        env.cleanup()


def test_offline_b_exits_and_relaunch_resumes_exact_game() -> None:
    print("=== Testing B exit saves game and relaunch restores exact game after connecting Wi-Fi ===")
    roms = [f"Game {i:02d} (USA).gba" for i in range(1, 21)]
    offline_ra = {r: {"status": "wifi_required", "total": 0, "offline_ready": 0} for r in roms}
    online_ra = {r: {"status": "ok", "earned": 5, "total": 25, "pending": 0, "offline_ready": 0} for r in roms}

    env = OfflineSandbox({"Game Boy Advance (GBA)": roms}, ra_responses=offline_ra, online=False)
    try:
        # Session 1 (offline): Preview -> A -> Warning -> B (exit to connect Wi-Fi)
        res1 = env.run_session(presenter_actions=[0, 2])
        assert res1["returncode"] == 0, res1["log_text"]
        assert res1["launched"] == "", "Should NOT launch game when user presses B on warning"
        assert env.resume_file.exists(), "resume_game.txt should be written on B exit from warning"

        interactive1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive1) == 2
        assert "WiFi Required for RA" not in interactive1[0]["message"]
        assert "RA: Disconnected" in interactive1[0]["message"]
        assert interactive1[1]["message"] == EXPECTED_WARNING
        picked_title = extract_title(interactive1[0]["message"])
        assert picked_title.startswith("Game "), f"Unexpected picked title: {picked_title!r}"

        # Session 2 (still offline): Relaunch -> lands on EXACT same game -> A -> Warning -> B (re-saves!)
        res2 = env.run_session(presenter_actions=[0, 2])
        assert res2["returncode"] == 0, res2["log_text"]
        assert res2["launched"] == ""
        assert env.resume_file.exists(), "Pressing B on warning again should re-save resume_game.txt"
        loading_msgs2 = [e["message"] for e in res2["presenter_log"] if e["timeout"] == "-1"]
        assert any("Loading previous game..." in m for m in loading_msgs2), loading_msgs2
        interactive2 = [e for e in res2["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive2) == 2
        assert extract_title(interactive2[0]["message"]) == picked_title

        # Session 3 (now connected to Wi-Fi!): Relaunch -> lands on EXACT same game with fresh RA -> A plays directly!
        env.set_online(True)
        env.set_ra_responses(online_ra, enabled=True)
        res3 = env.run_session(presenter_actions=[0])
        assert res3["returncode"] == 0, res3["log_text"]
        assert not env.resume_file.exists(), "resume_game.txt should be consumed once restored"

        interactive3 = [e for e in res3["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive3) == 1, f"Expected direct launch with no warning when online, got {interactive3}"
        assert extract_title(interactive3[0]["message"]) == picked_title
        assert "RA: 5/25" in interactive3[0]["message"]
        assert "WiFi Required for RA" not in interactive3[0]["message"]
        assert picked_title in res3["launched"], f"Expected {picked_title!r} in launched {res3['launched']!r}"

        # Session 4: Next launch rolls normally (shows "Finding a random game...", not "Loading previous game...")
        res4 = env.run_session(presenter_actions=[2])
        assert res4["returncode"] == 0, res4["log_text"]
        loading_msgs4 = [e["message"] for e in res4["presenter_log"] if e["timeout"] == "-1"]
        assert any("Finding a random game..." in m for m in loading_msgs4), loading_msgs4
        assert not env.resume_file.exists(), "Normal B quit on preview must NOT write resume_game.txt"
        print("  PASS (B exit saves, relaunch restores exact game & refreshes RA, consumes resume state)")
    finally:
        env.cleanup()


def test_no_warning_for_offline_ready_or_non_ra_games() -> None:
    print("=== Testing no warning (and no curl call) for offline_ready, none, incompatible, unsupported, and MinUI ===")
    cases = [
        ("offline_ready=1", {"status": "ok", "earned": 3, "total": 10, "pending": 0, "offline_ready": 1}, True, True),
        ("status=none", {"status": "none", "total": 0}, True, True),
        ("status=incompatible", {"status": "incompatible", "total": 0}, True, True),
        ("status=unsupported", {"status": "unsupported", "total": 0}, True, True),
        ("RA disabled", {}, True, False),
        ("MinUI", {}, False, False),
    ]
    for label, ra_resp, nextui, ra_enabled in cases:
        env = OfflineSandbox(
            {"Game Boy Advance (GBA)": ["Solo (USA).gba"]},
            ra_responses={"Solo (USA).gba": ra_resp} if ra_resp else {},
            nextui=nextui,
            ra_enabled=ra_enabled,
            online=False,
        )
        try:
            res = env.run_session(presenter_actions=[0])
            assert res["returncode"] == 0, f"{label} failed: {res['log_text']}"
            interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
            assert len(interactive) == 1, f"{label}: expected no warning, got {interactive}"
            assert res["curl_log"] == [], f"{label}: should not call curl, got {res['curl_log']}"
            assert res["launched"].endswith("Solo (USA).gba")
        finally:
            env.cleanup()
    print("  PASS (all non-wifi-dependent cases launch straight into game without warning)")


def test_resume_preserves_active_filters_and_handles_missing_rom() -> None:
    print("=== Testing resume preserves active filters and gracefully falls back if saved ROM is gone/hidden ===")
    env = OfflineSandbox(
        {
            "Game Boy (GB)": ["Tetris (World).gb"],
            "Game Boy Advance (GBA)": ["Metroid (USA).gba", "Zelda (USA).gba"],
        },
        ra_responses={
            "Tetris (World).gb": {"status": "none", "total": 0},
            "Metroid (USA).gba": {"status": "ok", "earned": 1, "total": 10, "offline_ready": 0},
            "Zelda (USA).gba": {"status": "ok", "earned": 2, "total": 20, "offline_ready": 0},
        },
        online=False,
    )
    try:
        # Session 1: X -> Filters -> Console=GBA + RA=Required -> preview GBA game -> A -> Warning -> B exit
        res1 = env.run_session(
            presenter_actions=[5, 0, 2],
            list_actions=[
                {"rc": 0, "select": "Filters"},
                {"rc": 0, "set_options": {"Console": "GBA", "RetroAchievements": "Required"}},
            ],
        )
        assert res1["returncode"] == 0, res1["log_text"]
        interactive1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        picked_title = extract_title(interactive1[1]["message"])
        assert picked_title in {"Metroid", "Zelda"}, picked_title
        assert env.resume_file.exists()

        # Session 2: Relaunch -> restores exact GBA game -> X opens More Options showing Filters (2 Active) -> B -> B quit
        res2 = env.run_session(
            presenter_actions=[5, 2],
            list_actions=[{"rc": 2}],
        )
        assert res2["returncode"] == 0, res2["log_text"]
        interactive2 = [e for e in res2["presenter_log"] if e["timeout"] == "0"]
        assert extract_title(interactive2[0]["message"]) == picked_title
        assert res2["list_log"][0]["items"][0] == "Filters (2 Active)", res2["list_log"]

        # Session 3: Write a stale/deleted ROM to resume_game.txt -> falls back to rolling a valid game cleanly
        env.resume_file.parent.mkdir(parents=True, exist_ok=True)
        env.resume_file.write_text("rom=Roms/Game Boy Advance (GBA)/Deleted Game.gba\n", encoding="utf-8")
        res3 = env.run_session(presenter_actions=[2])
        assert res3["returncode"] == 0, res3["log_text"]
        assert not env.resume_file.exists()
        interactive3 = [e for e in res3["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive3) == 1
        assert extract_title(interactive3[0]["message"]) in {"Tetris", "Metroid", "Zelda"}
        print("  PASS (resume preserves filters & stale resume falls back cleanly)")
    finally:
        env.cleanup()


def test_failed_filter_search_preserves_needs_wifi_state() -> None:
    print("=== Testing failed filtered search preserves RA_NEEDS_WIFI for currently previewed game ===")
    env = OfflineSandbox(
        {
            "Game Boy (GB)": ["GBNoAch (USA).gb"],
            "Game Boy Advance (GBA)": ["GBAAch (USA).gba"],
        },
        ra_responses={
            "GBNoAch (USA).gb": {"status": "none", "total": 0},
            "GBAAch (USA).gba": {"status": "ok", "earned": 1, "total": 10, "offline_ready": 0},
        },
        online=False,
    )
    try:
        # Pre-seed resume so we deterministically start on GBAAch (offline_ready=0 -> needs wifi)
        env.resume_file.parent.mkdir(parents=True, exist_ok=True)
        env.resume_file.write_text("rom=Roms/Game Boy Advance (GBA)/GBAAch (USA).gba\n", encoding="utf-8")

        # Preview GBAAch -> X -> Filters -> Console=GB + RA=Required (0 matches; inspects GBNoAch with status=none)
        # -> back to GBAAch preview -> press A -> MUST still show offline warning! -> press B exit
        res = env.run_session(
            presenter_actions=[5, 0, 2],
            list_actions=[
                {"rc": 0, "select": "Filters"},
                {"rc": 0, "set_options": {"Console": "GB", "RetroAchievements": "Required"}},
            ],
        )
        assert res["returncode"] == 0, res["log_text"]
        interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive) == 3, f"Expected initial preview, restored preview, and offline warning, got {interactive}"
        assert extract_title(interactive[1]["message"]) == "GBAAch"
        assert interactive[2]["message"] == EXPECTED_WARNING
        assert env.resume_file.exists()
        print("  PASS (failed filtered search preserves RA_NEEDS_WIFI)")
    finally:
        env.cleanup()


def test_busybox_ash_compatibility() -> None:
    if not shutil.which("busybox"):
        print("=== Skipping BusyBox ash test (busybox not installed) ===")
        return
    print("=== Testing offline warning & resume under BusyBox ash ===")
    env = OfflineSandbox(
        {"Game Boy Advance (GBA)": ["Alpha & Beta = 1 (USA).gba", "Gamma (USA).gba"]},
        ra_responses={
            "Alpha & Beta = 1 (USA).gba": {"status": "ok", "earned": 2, "total": 10, "offline_ready": 0},
            "Gamma (USA).gba": {"status": "ok", "earned": 3, "total": 10, "offline_ready": 0},
        },
        online=False,
    )
    try:
        env.resume_file.parent.mkdir(parents=True, exist_ok=True)
        env.resume_file.write_text("rom=Roms/Game Boy Advance (GBA)/Alpha & Beta = 1 (USA).gba\n", encoding="utf-8")

        res1 = env.run_session(presenter_actions=[0, 2], shell_cmd=["busybox", "ash"])
        assert res1["returncode"] == 0, res1["log_text"]
        interactive1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        assert extract_title(interactive1[0]["message"]) == "Alpha & Beta = 1"
        assert interactive1[1]["message"] == EXPECTED_WARNING
        assert env.resume_file.exists()

        env.set_online(True)
        res2 = env.run_session(presenter_actions=[0], shell_cmd=["busybox", "ash"])
        assert res2["returncode"] == 0, res2["log_text"]
        assert res2["launched"].endswith("Alpha & Beta = 1 (USA).gba")
        assert not env.resume_file.exists()
        print("  PASS (BusyBox ash offline warning & special-char resume)")
    finally:
        env.cleanup()


def test_real_curl_connectivity_check() -> None:
    if not shutil.which("curl"):
        print("=== Skipping real curl connectivity test (curl not installed) ===")
        return
    print("=== Testing real curl is_internet_connected() against live server vs unreachable port ===")
    import http.server
    import threading

    class QuietHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_HEAD(self):
            self.send_response(200)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    env = OfflineSandbox(
        {"Game Boy Advance (GBA)": ["Metroid (USA).gba"]},
        ra_responses={
            "Metroid (USA).gba": {"status": "ok", "earned": 12, "total": 40, "pending": 0, "offline_ready": 0}
        },
    )
    try:
        # Remove fake curl so launch.sh invokes the real system curl
        (env.pak_dir / "bin" / "tg5040" / "curl").unlink()

        # Reachable RA_API_URL -> goes straight into game without warning
        res_online = env.run_session(
            presenter_actions=[0],
            extra_env={"RA_API_URL": f"http://127.0.0.1:{port}/dorequest.php"},
        )
        assert res_online["returncode"] == 0, res_online["log_text"]
        interactive_on = [e for e in res_online["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive_on) == 1, f"Expected no warning when server reachable, got {interactive_on}"
        assert res_online["launched"].endswith("Metroid (USA).gba")

        # Unreachable RA_API_URL -> shows offline warning
        res_offline = env.run_session(
            presenter_actions=[0, 2],
            extra_env={"RA_API_URL": "http://127.0.0.1:1/dorequest.php"},
        )
        assert res_offline["returncode"] == 0, res_offline["log_text"]
        interactive_off = [e for e in res_offline["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive_off) == 2, f"Expected offline warning when unreachable, got {interactive_off}"
        assert interactive_off[1]["message"] == EXPECTED_WARNING
        assert env.resume_file.exists()
        print("  PASS (real curl connectivity check online & offline)")
    finally:
        server.shutdown()
        env.cleanup()


def test_nextui_wifi_disabled_warns_even_when_online_and_resumes_after_enabling() -> None:
    print("=== Testing NextUI wifi=0 warns even when OS is online, skips curl, and resumes after enabling ===")
    env = OfflineSandbox(
        {"Game Boy Color (GBC)": ["LEGO Island 2 (Europe).gbc", "Pokemon Crystal (USA).gbc"]},
        ra_responses={
            "LEGO Island 2 (Europe).gbc": {"status": "ok", "earned": 0, "total": 13, "pending": 0, "offline_ready": 0},
            "Pokemon Crystal (USA).gbc": {"status": "ok", "earned": 4, "total": 50, "pending": 0, "offline_ready": 0},
        },
        online=True,
        wifi_enabled=False,
    )
    try:
        # Session 1: OS curl would succeed, but NextUI wifi=0 -> warns without calling curl; B exits & saves resume
        res1 = env.run_session(presenter_actions=[0, 2])
        assert res1["returncode"] == 0, res1["log_text"]
        assert res1["launched"] == ""
        assert res1["curl_log"] == [], f"Should skip curl when NextUI wifi=0, got {res1['curl_log']}"
        assert env.resume_file.exists()

        interactive1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive1) == 2, f"Expected preview + wifi disabled warning, got {interactive1}"
        assert interactive1[1]["message"] == EXPECTED_WIFI_DISABLED_WARNING, interactive1[1]["message"]
        assert interactive1[1]["confirm_button"] == "A"
        assert interactive1[1]["confirm_text"] == "PLAY"
        assert interactive1[1]["cancel_button"] == "B"
        assert interactive1[1]["cancel_text"] == "EXIT"
        assert interactive1[1]["show_hardware_group"] is True
        picked_title = extract_title(interactive1[0]["message"])

        # Session 2: User turns wifi=1 in NextUI Settings -> relaunch restores exact game & plays directly
        env.set_wifi_enabled(True)
        res2 = env.run_session(presenter_actions=[0])
        assert res2["returncode"] == 0, res2["log_text"]
        interactive2 = [e for e in res2["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive2) == 1, f"Expected direct launch once wifi=1 & online, got {interactive2}"
        assert extract_title(interactive2[0]["message"]) == picked_title
        assert len(res2["curl_log"]) == 1, f"Expected curl connectivity check once wifi=1, got {res2['curl_log']}"
        assert picked_title in res2["launched"], res2["launched"]
        assert not env.resume_file.exists()

        # Session 3: wifi=0 + pressing A plays anyway without saving resume_game.txt
        env.set_wifi_enabled(False)
        res3 = env.run_session(presenter_actions=[0, 0])
        assert res3["returncode"] == 0, res3["log_text"]
        interactive3 = [e for e in res3["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive3) == 2
        assert interactive3[1]["message"] == EXPECTED_WIFI_DISABLED_WARNING
        assert res3["launched"] != ""
        assert not env.resume_file.exists()
        print("  PASS (NextUI wifi=0 warns even when OS online, B saves resume, A plays anyway)")
    finally:
        env.cleanup()


def test_nextui_wifi_setting_edge_cases() -> None:
    print("=== Testing missing wifi=, wifi=0 with offline_ready=1, and CRLF/duplicate wifi= lines ===")
    # 1. Missing wifi= line defaults to disabled (matching NextUI CFG_DEFAULT_WIFI = false)
    env_missing = OfflineSandbox(
        {"Game Boy Color (GBC)": ["LEGO Island 2 (Europe).gbc"]},
        ra_responses={
            "LEGO Island 2 (Europe).gbc": {"status": "ok", "earned": 0, "total": 13, "pending": 0, "offline_ready": 0}
        },
        online=True,
        wifi_enabled=None,
    )
    try:
        res = env_missing.run_session(presenter_actions=[0, 2])
        assert res["returncode"] == 0, res["log_text"]
        interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive) == 2
        assert interactive[1]["message"] == EXPECTED_WIFI_DISABLED_WARNING
        assert res["curl_log"] == []
        assert env_missing.resume_file.exists()

        # 2. CRLF + duplicate wifi= entries (last entry wifi=1 wins, wifiDiagnostics=0 ignored)
        env_missing.resume_file.unlink()
        env_missing.settings_file.write_bytes(
            b"wifi=0\r\nwifiDiagnostics=0\r\nwifi=1\r\nraEnable=1\r\nraAuthenticated=1\r\nraUsername=alice\r\nraToken=tok\r\n"
        )
        res_crlf = env_missing.run_session(presenter_actions=[0])
        assert res_crlf["returncode"] == 0, res_crlf["log_text"]
        interactive_crlf = [e for e in res_crlf["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive_crlf) == 1, f"Expected no warning for CRLF wifi=1, got {interactive_crlf}"
        assert len(res_crlf["curl_log"]) == 1
        assert res_crlf["launched"].endswith("LEGO Island 2 (Europe).gbc")
    finally:
        env_missing.cleanup()

    # 3. wifi=0 with offline_ready=1 launches straight in with NO warning
    env_cached = OfflineSandbox(
        {"Game Boy Color (GBC)": ["Cached Game (USA).gbc"]},
        ra_responses={
            "Cached Game (USA).gbc": {"status": "ok", "earned": 2, "total": 10, "pending": 0, "offline_ready": 1}
        },
        online=False,
        wifi_enabled=False,
    )
    try:
        res_cached = env_cached.run_session(presenter_actions=[0])
        assert res_cached["returncode"] == 0, res_cached["log_text"]
        interactive_cached = [e for e in res_cached["presenter_log"] if e["timeout"] == "0"]
        assert len(interactive_cached) == 1, f"Expected no warning for offline_ready=1, got {interactive_cached}"
        assert res_cached["curl_log"] == []
        assert res_cached["launched"].endswith("Cached Game (USA).gbc")
    finally:
        env_cached.cleanup()

    print("  PASS (missing wifi=, CRLF/duplicate wifi=1, and wifi=0 + offline_ready=1)")


def main() -> int:
    test_online_play_goes_straight_into_game_without_warning()
    test_offline_play_shows_warning_and_a_launches_game()
    test_offline_b_exits_and_relaunch_resumes_exact_game()
    test_no_warning_for_offline_ready_or_non_ra_games()
    test_resume_preserves_active_filters_and_handles_missing_rom()
    test_failed_filter_search_preserves_needs_wifi_state()
    test_nextui_wifi_disabled_warns_even_when_online_and_resumes_after_enabling()
    test_nextui_wifi_setting_edge_cases()
    test_real_curl_connectivity_check()
    test_busybox_ash_compatibility()
    print("\nALL OFFLINE RA WARNING TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
