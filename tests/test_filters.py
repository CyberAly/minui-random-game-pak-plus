#!/usr/bin/env python3
"""End-to-end tests for More Options, JSON Filters menu (Console & RetroAchievements), and shuffle logic."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_presenter(bin_path: Path, state_dir: Path) -> None:
    """Fake minui-presenter that logs every call and pops exit codes for interactive previews (--timeout 0)."""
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
action_btn = None
action_text = None
action_show = False
inaction_btn = None
inaction_text = None
inaction_show = False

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
    elif a == "--action-button" and i + 1 < len(args):
        action_btn = args[i + 1]; i += 2
    elif a == "--action-text" and i + 1 < len(args):
        action_text = args[i + 1]; i += 2
    elif a == "--action-show":
        action_show = True; i += 1
    elif a == "--inaction-button" and i + 1 < len(args):
        inaction_btn = args[i + 1]; i += 2
    elif a == "--inaction-text" and i + 1 < len(args):
        inaction_text = args[i + 1]; i += 2
    elif a == "--inaction-show":
        inaction_show = True; i += 1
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
    "action_button": action_btn,
    "action_text": action_text,
    "action_show": action_show,
    "inaction_button": inaction_btn,
    "inaction_text": inaction_text,
    "inaction_show": inaction_show,
}}
with open(log_file, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(entry) + "\\n")

if timeout == "-1":
    sys.exit(0)
if timeout != "0":
    sys.exit(0)

actions = json.loads(actions_file.read_text(encoding="utf-8"))
if not actions:
    sys.exit(2)
rc = actions.pop(0)
actions_file.write_text(json.dumps(actions), encoding="utf-8")
sys.exit(int(rc))
"""
    write_executable(bin_path, script)


def make_fake_list(bin_path: Path, state_dir: Path) -> None:
    """Fake minui-list supporting both --format text and --format json --write-value state."""
    script = f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

state_dir = Path({str(state_dir)!r})
log_file = state_dir / "list_log.jsonl"
actions_file = state_dir / "list_actions.json"

args = sys.argv[1:]
title = ""
menu_file = ""
write_loc = ""
write_val = "selected"
fmt = "json"
confirm_text = ""
action_btn = ""
action_text = ""
always_show_confirm = False

i = 0
while i < len(args):
    a = args[i]
    if a == "--title" and i + 1 < len(args):
        title = args[i + 1]; i += 2
    elif a == "--file" and i + 1 < len(args):
        menu_file = args[i + 1]; i += 2
    elif a == "--write-location" and i + 1 < len(args):
        write_loc = args[i + 1]; i += 2
    elif a == "--write-value" and i + 1 < len(args):
        write_val = args[i + 1]; i += 2
    elif a == "--format" and i + 1 < len(args):
        fmt = args[i + 1]; i += 2
    elif a == "--confirm-text" and i + 1 < len(args):
        confirm_text = args[i + 1]; i += 2
    elif a == "--action-button" and i + 1 < len(args):
        action_btn = args[i + 1]; i += 2
    elif a == "--action-text" and i + 1 < len(args):
        action_text = args[i + 1]; i += 2
    elif a == "--always-show-confirm":
        always_show_confirm = True; i += 1
    else:
        i += 1

raw = Path(menu_file).read_text(encoding="utf-8")
if fmt == "text":
    items = [line.strip() for line in raw.splitlines() if line.strip()]
    log_entry = {{"title": title, "items": items, "format": fmt}}
else:
    data = json.loads(raw)
    log_entry = {{
        "title": title,
        "format": fmt,
        "write_value": write_val,
        "confirm_text": confirm_text,
        "action_button": action_btn,
        "action_text": action_text,
        "always_show_confirm": always_show_confirm,
        "data": data,
    }}

with open(log_file, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(log_entry) + "\\n")

actions = json.loads(actions_file.read_text(encoding="utf-8"))
if not actions:
    sys.exit(2)
action = actions.pop(0)
actions_file.write_text(json.dumps(actions), encoding="utf-8")

rc = int(action["rc"])
if fmt == "text":
    if rc == 0:
        sel = action["select"]
        if sel not in items:
            sys.stderr.write(f"Requested item {{sel!r}} not in {{items!r}}\\n")
            sys.exit(1)
        if write_loc:
            Path(write_loc).write_text(sel, encoding="utf-8")
else:
    # Simulate LEFT/RIGHT cycling via action["set_options"] = {{"Console": "GBA", "RetroAchievements": "Required"}}
    updates = action.get("set_options", {{}})
    for item in data["items"]:
        if item["name"] in updates:
            val = updates[item["name"]]
            if val not in item["options"]:
                sys.stderr.write(f"Option {{val!r}} not in {{item['options']!r}} for {{item['name']!r}}\\n")
                sys.exit(1)
            item["selected"] = item["options"].index(val)
    if write_val == "state" and write_loc:
        # Match minui-list pretty JSON output (name before selected before options)
        out_items = []
        for item in data["items"]:
            out_items.append({{
                "name": item["name"],
                "selected": item.get("selected", 0),
                "options": item.get("options", []),
                "features": item.get("features", {{}}),
            }})
        out_obj = {{"selected": data.get("selected", 0), "items": out_items}}
        Path(write_loc).write_text(json.dumps(out_obj, indent=4), encoding="utf-8")

sys.exit(rc)
"""
    write_executable(bin_path, script)


def make_fake_ra_helper(bin_path: Path, state_dir: Path, responses: dict, enabled: bool = True) -> None:
    """Fake ra-helper that logs lookups and returns scripted key=val responses by ROM filename."""
    script = f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

state_dir = Path({str(state_dir)!r})
log_file = state_dir / "ra_log.jsonl"
responses = {json.dumps(responses)}
enabled = {enabled!r}

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "check-config":
    print("enabled=1" if enabled else "enabled=0")
    sys.exit(0 if enabled else 1)

if cmd == "lookup":
    args = sys.argv[2:]
    rom = ""
    emu = ""
    offline_only = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--rom" and i + 1 < len(args):
            rom = args[i + 1]; i += 2
        elif a == "--emu" and i + 1 < len(args):
            emu = args[i + 1]; i += 2
        elif a == "--offline-only":
            offline_only = True; i += 1
        else:
            i += 1

    name = Path(rom).name
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({{"rom": name, "emu": emu, "offline_only": offline_only}}) + "\\n")

    spec = responses.get(name, {{"status": "unsupported", "total": 0}})
    if isinstance(spec, list):
        seq_file = state_dir / f"ra_seq_{{name}}.idx"
        idx = int(seq_file.read_text()) if seq_file.exists() else 0
        chosen = spec[min(idx, len(spec) - 1)]
        seq_file.write_text(str(idx + 1))
    elif isinstance(spec, dict) and "online" in spec:
        chosen = spec["offline"] if offline_only else spec["online"]
    else:
        chosen = spec

    for k, v in chosen.items():
        print(f"{{k}}={{v}}")
    sys.exit(0)

sys.exit(2)
"""
    write_executable(bin_path, script)


def run_launch_scenario(
    roms_by_folder: dict[str, list[str]],
    ra_responses: dict,
    presenter_actions: list[int],
    list_actions: list[dict],
    nextui: bool = True,
    ra_enabled: bool = True,
    empty_folders: list[str] | None = None,
    disabled_folders: list[str] | None = None,
) -> dict:
    tmpdir = Path(tempfile.mkdtemp(prefix="filters_test_"))
    try:
        pak_dir = tmpdir / "Random Game.pak"
        sdcard = tmpdir / "SDCARD"
        logs_dir = tmpdir / "logs"
        userdata = tmpdir / "userdata"
        state_dir = tmpdir / "state"

        for d in [pak_dir, sdcard / "Roms", logs_dir, userdata, state_dir]:
            d.mkdir(parents=True, exist_ok=True)

        shutil.copy2(REPO_ROOT / "launch.sh", pak_dir / "launch.sh")
        (pak_dir / "launch.sh").chmod(0o755)

        if nextui:
            settings = sdcard / ".userdata" / "shared" / "minuisettings.txt"
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text("wifi=1\nraEnable=1\nraAuthenticated=1\nraUsername=alice\nraToken=tok\n")

        (sdcard / ".userdata" / "shared" / ".minui").mkdir(parents=True, exist_ok=True)

        def create_emu(tag: str) -> None:
            emu_launch = sdcard / "Emus" / "tg5040" / f"{tag}.pak" / "launch.sh"
            write_executable(
                emu_launch,
                f"#!/bin/sh\nprintf '%s\\n' \"$1\" > {str(state_dir / 'launched.txt')!r}\nexit 0\n",
            )

        def folder_tag(folder: str) -> str:
            import re
            matches = re.findall(r"\(([^)]*)\)", folder)
            return matches[-1] if matches else ""

        for folder, rom_names in roms_by_folder.items():
            rom_dir = sdcard / "Roms" / folder
            rom_dir.mkdir(parents=True, exist_ok=True)
            tag = folder_tag(folder)
            if tag:
                create_emu(tag)
            for rom_name in rom_names:
                (rom_dir / rom_name).write_bytes(b"ROMDATA")

        for folder in (empty_folders or []):
            (sdcard / "Roms" / folder).mkdir(parents=True, exist_ok=True)
            tag = folder_tag(folder)
            if tag:
                create_emu(tag)

        for folder in (disabled_folders or []):
            d = sdcard / "Roms" / folder
            d.mkdir(parents=True, exist_ok=True)
            (d / "Ignored.rom").write_bytes(b"ROMDATA")

        plat_bin = pak_dir / "bin" / "tg5040"
        make_fake_presenter(plat_bin / "minui-presenter", state_dir)
        make_fake_presenter(plat_bin / "minui-presenter-nextui", state_dir)
        make_fake_list(plat_bin / "minui-list", state_dir)
        make_fake_list(plat_bin / "minui-list-nextui", state_dir)
        for arch in ("arm", "arm64"):
            make_fake_ra_helper(pak_dir / "bin" / arch / "ra-helper", state_dir, ra_responses, enabled=ra_enabled)

        (state_dir / "presenter_actions.json").write_text(json.dumps(presenter_actions), encoding="utf-8")
        (state_dir / "list_actions.json").write_text(json.dumps(list_actions), encoding="utf-8")

        env = os.environ.copy()
        env.update(
            {
                "PLATFORM": "tg5040",
                "SDCARD_PATH": str(sdcard),
                "LOGS_PATH": str(logs_dir),
                "USERDATA_PATH": str(userdata),
            }
        )

        proc = subprocess.run(
            ["sh", str(pak_dir / "launch.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

        def read_jsonl(p: Path) -> list[dict]:
            if not p.exists():
                return []
            return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

        launched = ""
        if (state_dir / "launched.txt").exists():
            launched = (state_dir / "launched.txt").read_text(encoding="utf-8").strip()

        log_text = ""
        log_path = logs_dir / "Random Game.txt"
        if log_path.exists():
            log_text = log_path.read_text(encoding="utf-8")

        return {
            "returncode": proc.returncode,
            "presenter_log": read_jsonl(state_dir / "presenter_log.jsonl"),
            "list_log": read_jsonl(state_dir / "list_log.jsonl"),
            "ra_log": read_jsonl(state_dir / "ra_log.jsonl"),
            "launched": launched,
            "log_text": log_text,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_syntax_and_deploy_dry_run() -> None:
    print("=== Testing script syntax and deploy.sh --dry-run ===")
    subprocess.run(["sh", "-n", str(REPO_ROOT / "launch.sh")], check=True)
    subprocess.run(["bash", "-n", str(REPO_ROOT / "scripts/deploy.sh")], check=True)

    proc = subprocess.run(
        [
            "bash",
            str(REPO_ROOT / "scripts/deploy.sh"),
            "--method",
            "local",
            "--storage",
            "/tmp",
            "--platform",
            "tg5040",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    out = proc.stdout + proc.stderr
    assert "/Tools/tg5040/Random Game Plus.pak" in out, out
    assert "bin/tg5040/minui-presenter" in out
    assert "bin/tg5040/minui-list" in out
    assert "bin/tg5040/minui-list-nextui" in out
    print("  PASS (syntax & deploy dry-run)")


def test_console_filter_only_and_populated_consoles() -> None:
    print("=== Testing Console filter shows only populated consoles & filters rolls ===")
    roms_by_folder = {
        "01) Game Boy (GB)": ["Tetris (World).gb", "Kirby (USA).gb"],
        "02) Game Boy Advance (GBA)": ["Metroid (USA).gba", "Zelda (USA).gba"],
        "03) PlayStation (PS)": ["Ridge Racer (USA).chd"],
    }
    empty_folders = ["04) Super Nintendo (SFC)", "05) Game Gear (GG)"]
    disabled_folders = ["06) Atari (A2600).disabled"]

    # X -> Filters -> select Console=GB, press A (SEARCH) -> Y reroll -> X -> check active count -> B -> B -> A play
    presenter_actions = [5, 4, 5, 0]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"Console": "GB"}},
        {"rc": 0, "select": "Filters (1 Active)"},
        {"rc": 2},
        {"rc": 2},
    ]

    res = run_launch_scenario(
        roms_by_folder,
        {},
        presenter_actions,
        list_actions,
        empty_folders=empty_folders,
        disabled_folders=disabled_folders,
    )
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    # Inspect Filters menu JSON: only GB, GBA, PS should appear (NOT SFC, GG, A2600!)
    filters_call = res["list_log"][1]
    assert filters_call["title"] == "Filters"
    assert filters_call["format"] == "json"
    assert filters_call["write_value"] == "state"
    assert filters_call["confirm_text"] == "SEARCH"
    assert filters_call["action_button"] == "Y"
    assert filters_call["action_text"] == "RESET"
    assert filters_call["always_show_confirm"] is True

    items = filters_call["data"]["items"]
    assert len(items) == 2
    assert items[0]["name"] == "Console"
    assert items[0]["options"] == ["Any", "GB", "GBA", "PS"]
    assert items[0]["selected"] == 0
    assert items[0]["features"]["draw_arrows"] is True
    assert items[1]["name"] == "RetroAchievements"
    assert items[1]["options"] == ["Any", "Required"]
    assert items[1]["selected"] == 0

    # Filtered roll #1 and #2 (Y reroll) must be Tetris and Kirby (different back-to-back!)
    previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
    assert len(previews) == 4
    p1 = previews[1]["message"]
    p2 = previews[2]["message"]
    assert ("Tetris" in p1) or ("Kirby" in p1), f"Expected GB game, got {p1!r}"
    assert ("Tetris" in p2) or ("Kirby" in p2), f"Expected GB game on reroll, got {p2!r}"
    assert p1 != p2, f"Expected different GB game on reroll, got {p1!r}"

    # Verify reopening Filters remembers Console=GB (index 1)
    assert res["list_log"][2]["items"] == ["Filters (1 Active)", "Hide Game"]
    reopened = res["list_log"][3]["data"]["items"]
    assert reopened[0]["selected"] == 1  # GB
    assert reopened[1]["selected"] == 0  # Any

    assert res["launched"].endswith(".gb")
    print("  PASS (Console filter & populated-only console list)")


def test_combined_console_and_ra_filter_and_reset() -> None:
    print("=== Testing combined Console + RetroAchievements filter, Y RESET, and B discard ===")
    roms_by_folder = {
        "Game Boy (GB)": ["GBNoAch (USA).gb", "GBAch (USA).gb"],
        "Game Boy Advance (GBA)": ["GBANoAch (USA).gba", "GBAAch1 (USA).gba", "GBAAch2 (USA).gba"],
    }
    ra_responses = {
        "GBNoAch (USA).gb": {"status": "none", "total": 0},
        "GBAch (USA).gb": {"status": "ok", "earned": 3, "total": 12, "offline_ready": 1},
        "GBANoAch (USA).gba": {"status": "none", "total": 0},
        "GBAAch1 (USA).gba": {"status": "ok", "earned": 5, "total": 25, "offline_ready": 1},
        "GBAAch2 (USA).gba": {"status": "ok", "earned": 1, "total": 10, "offline_ready": 0},
    }

    # 1) Initial preview -> X -> Filters -> set Console=GBA + RetroAchievements=Required -> A (SEARCH)
    # 2) Preview #1 (GBA+RA) -> Y reroll -> Preview #2 (the OTHER GBA+RA game)
    # 3) X -> Filters (2 Active) -> change to Console=GB then press B (discard!) -> B back to preview
    # 4) Preview #3 (still same game!) -> X -> Filters (2 Active) -> press Y (RESET) -> press A (SEARCH unfiltered)
    # 5) Preview #4 -> B quit
    presenter_actions = [5, 4, 5, 5, 2]
    list_actions = [
        # Step 1: set both Console=GBA and RetroAchievements=Required
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"Console": "GBA", "RetroAchievements": "Required"}},
        # Step 3: verify 2 Active, modify draft then press B to discard
        {"rc": 0, "select": "Filters (2 Active)"},
        {"rc": 2, "set_options": {"Console": "GB", "RetroAchievements": "Any"}},
        {"rc": 2},
        # Step 4: verify still 2 Active, press Y (RESET -> rc=4), then A (SEARCH -> rc=0)
        {"rc": 0, "select": "Filters (2 Active)"},
        {"rc": 4},
        {"rc": 0},
    ]

    res = run_launch_scenario(roms_by_folder, ra_responses, presenter_actions, list_actions)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
    assert len(previews) == 5

    # Both filtered rolls must be GBAAch1 / GBAAch2 and not repeat back-to-back
    p1 = previews[1]["message"]
    p2 = previews[2]["message"]
    assert ("GBAAch1" in p1) or ("GBAAch2" in p1), f"Expected GBA+RA game, got {p1!r}"
    assert ("GBAAch1" in p2) or ("GBAAch2" in p2), f"Expected GBA+RA game on reroll, got {p2!r}"
    assert p1 != p2

    # Ensure non-GBA ROMs were NOT queried during the two GBA+RA filtered rolls
    # (Skip index 0 which is the initial unfiltered roll)
    # After step 4 reset, there is 1 more lookup at the end, so slice [1:-1]
    filtered_ra_calls = res["ra_log"][1:-1]
    assert len(filtered_ra_calls) >= 2
    assert all(c["emu"] == "GBA" for c in filtered_ra_calls), f"Non-GBA ROM queried during GBA filter: {filtered_ra_calls}"

    # Verify B-cancel kept preview & active filters
    assert previews[3]["message"] == p2
    assert res["list_log"][5]["items"] == ["Filters (2 Active)", "Hide Game"]

    # Verify Y (RESET) redrew Filters with both options reset to 0 ("Any")
    after_reset = res["list_log"][7]["data"]["items"]
    assert after_reset[0]["selected"] == 0
    assert after_reset[1]["selected"] == 0
    print("  PASS (combined Console + RA filter, Y RESET, B discard)")


def test_console_with_no_ra_keeps_console_filter() -> None:
    print("=== Testing Console + RA with 0 RA matches on that console ===")
    roms_by_folder = {
        "Game Boy (GB)": ["GB1 (USA).gb", "GB2 (USA).gb"],
        "Game Boy Advance (GBA)": ["GBAAch (USA).gba"],
    }
    ra_responses = {
        "GB1 (USA).gb": {"status": "none", "total": 0},
        "GB2 (USA).gb": {"status": "unsupported", "total": 0},
        "GBAAch (USA).gba": {"status": "ok", "earned": 1, "total": 10, "offline_ready": 1},
    }

    # X -> Filters -> Console=GB + RetroAchievements=Required -> 0 matches toast ->
    # X -> verify Filters (1 Active) with Console=GB kept and RA reset to Any -> B -> B -> quit
    presenter_actions = [5, 5, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"Console": "GB", "RetroAchievements": "Required"}},
        {"rc": 0, "select": "Filters (1 Active)"},
        {"rc": 2},
        {"rc": 2},
    ]

    res = run_launch_scenario(roms_by_folder, ra_responses, presenter_actions, list_actions)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
    assert any("No GB games with" in m and "RetroAchievements found." in m for m in toasts), f"Unexpected toasts: {toasts}"

    # Verify Console=GB stayed selected while RetroAchievements was disabled back to Any
    reopened = res["list_log"][3]["data"]["items"]
    assert reopened[0]["selected"] == 1  # GB
    assert reopened[1]["selected"] == 0  # Any
    print("  PASS (0 RA matches on console disables RA while keeping Console)")


def test_single_matching_game_reroll() -> None:
    print("=== Testing single matching game reroll ===")
    roms_by_folder = {
        "Game Boy Advance (GBA)": ["No1 (USA).gba", "No2 (USA).gba", "OnlyRA (USA).gba"],
    }
    ra_responses = {
        "No1 (USA).gba": {"status": "none", "total": 0},
        "No2 (USA).gba": {"status": "unsupported", "total": 0},
        "OnlyRA (USA).gba": {"status": "ok", "earned": 0, "total": 5, "offline_ready": 1},
    }
    presenter_actions = [5, 4, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"RetroAchievements": "Required"}},
    ]
    res = run_launch_scenario(roms_by_folder, ra_responses, presenter_actions, list_actions)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"
    previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
    assert len(previews) == 3
    assert "OnlyRA" in previews[1]["message"]
    assert "OnlyRA" in previews[2]["message"]
    print("  PASS (single matching game reroll)")


def test_offline_fallback_finds_cached_game() -> None:
    print("=== Testing offline fallback switches to --offline-only and finds cached RA game ===")
    roms_by_folder = {
        "Game Boy Advance (GBA)": [
            "Uncached1 (USA).gba",
            "Uncached2 (USA).gba",
            "Uncached3 (USA).gba",
            "Uncached4 (USA).gba",
            "CachedRA (USA).gba",
        ],
    }
    ra_responses = {
        "Uncached1 (USA).gba": {"status": "wifi_required", "total": 0},
        "Uncached2 (USA).gba": {"status": "wifi_required", "total": 0},
        "Uncached3 (USA).gba": {"status": "wifi_required", "total": 0},
        "Uncached4 (USA).gba": {"status": "wifi_required", "total": 0},
        "CachedRA (USA).gba": {
            "online": {"status": "wifi_required", "total": 30, "earned": 0, "offline_ready": 0},
            "offline": {"status": "wifi_required", "total": 30, "earned": 0, "offline_ready": 0},
        },
    }
    presenter_actions = [5, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"RetroAchievements": "Required"}},
    ]
    res = run_launch_scenario(roms_by_folder, ra_responses, presenter_actions, list_actions)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
    assert "CachedRA" in previews[1]["message"]
    assert "RA: 30 Achievements" in previews[1]["message"]

    shuffle_lookups = res["ra_log"][1:]
    online_wifi_fails = [x for x in shuffle_lookups if not x["offline_only"] and x["rom"] != "CachedRA (USA).gba"]
    assert len(online_wifi_fails) <= 2
    print("  PASS (offline fallback finds cached game)")


def test_offline_no_cached_games() -> None:
    print("=== Testing offline with no cached RA games shows Wi-Fi toast ===")
    roms = ["U1 (USA).gba", "U2 (USA).gba", "U3 (USA).gba", "U4 (USA).gba"]
    roms_by_folder = {"Game Boy Advance (GBA)": roms}
    ra_responses = {r: {"status": "wifi_required", "total": 0} for r in roms}
    presenter_actions = [5, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"RetroAchievements": "Required"}},
    ]
    res = run_launch_scenario(roms_by_folder, ra_responses, presenter_actions, list_actions)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
    assert any("Connect to Wi-Fi" in m for m in toasts), f"Expected Wi-Fi toast, got {toasts}"

    shuffle_lookups = res["ra_log"][1:]
    assert len(shuffle_lookups) == 4
    assert sum(1 for x in shuffle_lookups if not x["offline_only"]) == 2
    assert sum(1 for x in shuffle_lookups if x["offline_only"]) == 2
    print("  PASS (offline with 0 cached games)")


def test_auth_invalid_during_shuffle() -> None:
    print("=== Testing auth_invalid mid-shuffle disables RA and hides RA row ===")
    presenter_actions = [5, 5, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"RetroAchievements": "Required"}},
        {"rc": 0, "select": "Filters"},
        {"rc": 2},
        {"rc": 2},
    ]
    res = run_launch_scenario(
        {"Game Boy Advance (GBA)": ["G1 (USA).gba"]},
        {"G1 (USA).gba": [{"status": "none", "total": 0}, {"status": "auth_invalid"}]},
        presenter_actions,
        list_actions,
    )
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"
    toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
    assert any("RetroAchievements login invalid." in m for m in toasts), f"Expected login invalid toast, got {toasts}"
    # After auth_invalid, RA row is omitted from Filters menu
    assert res["list_log"][2] == {"title": "More Options", "items": ["Filters", "Hide Game"], "format": "text"}
    reopened_items = res["list_log"][3]["data"]["items"]
    assert [it["name"] for it in reopened_items] == ["Console"]
    print("  PASS (auth_invalid mid-shuffle & recovery)")


def test_minui_shows_console_only_in_filters() -> None:
    print("=== Testing MinUI (non-NextUI) shows Console filter cleanly without RA row ===")
    roms_by_folder = {
        "Game Boy (GB)": ["Tetris (USA).gb"],
        "Game Boy Advance (GBA)": ["Metroid (USA).gba"],
    }
    presenter_actions = [5, 2]
    list_actions = [
        {"rc": 0, "select": "Filters"},
        {"rc": 0, "set_options": {"Console": "GB"}},
    ]
    res = run_launch_scenario(roms_by_folder, {}, presenter_actions, list_actions, nextui=False, ra_enabled=False)
    assert res["returncode"] == 0, f"launch.sh failed: {res['log_text']}"

    filters_items = res["list_log"][1]["data"]["items"]
    assert [it["name"] for it in filters_items] == ["Console"]
    assert filters_items[0]["options"] == ["Any", "GB", "GBA"]

    previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
    assert "Tetris" in previews[1]["message"]
    print("  PASS (MinUI Console-only Filters menu)")


def test_missing_env_vars_and_help() -> None:
    print("=== Testing missing env vars error, --help, and relative ./launch.sh ===")
    clean_env = {k: v for k, v in os.environ.items() if k not in ("PLATFORM", "SDCARD_PATH", "LOGS_PATH", "USERDATA_PATH")}

    # Running ./launch.sh without MinUI env vars should fail cleanly with guidance
    proc = subprocess.run(
        ["sh", "./launch.sh"],
        cwd=str(REPO_ROOT),
        env=clean_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 1, f"Expected exit code 1, got {proc.returncode}"
    assert "Missing required MinUI/NextUI environment variable(s): PLATFORM, SDCARD_PATH, LOGS_PATH, USERDATA_PATH" in proc.stderr, proc.stderr
    assert "./scripts/deploy.sh --help" in proc.stderr, proc.stderr
    assert "/.txt" not in proc.stderr, proc.stderr

    # Partial env vars should report only the missing ones
    partial_env = clean_env.copy()
    partial_env["PLATFORM"] = "tg5040"
    partial_env["SDCARD_PATH"] = "/tmp/fake_sd"
    proc_partial = subprocess.run(
        ["sh", "./launch.sh"],
        cwd=str(REPO_ROOT),
        env=partial_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc_partial.returncode == 1, f"Expected exit code 1, got {proc_partial.returncode}"
    assert "Missing required MinUI/NextUI environment variable(s): LOGS_PATH, USERDATA_PATH" in proc_partial.stderr, proc_partial.stderr

    # --help should exit 0 and print usage to stdout
    proc_help = subprocess.run(
        ["sh", "./launch.sh", "--help"],
        cwd=str(REPO_ROOT),
        env=clean_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc_help.returncode == 0, f"Expected exit code 0 for --help, got {proc_help.returncode}"
    assert "Required environment variables" in proc_help.stdout, proc_help.stdout
    print("  PASS (missing env vars & --help)")


def main() -> int:
    test_syntax_and_deploy_dry_run()
    test_missing_env_vars_and_help()
    test_console_filter_only_and_populated_consoles()
    test_combined_console_and_ra_filter_and_reset()
    test_console_with_no_ra_keeps_console_filter()
    test_single_matching_game_reroll()
    test_offline_fallback_finds_cached_game()
    test_offline_no_cached_games()
    test_auth_invalid_during_shuffle()
    test_minui_shows_console_only_in_filters()
    print("\nALL FILTER TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
