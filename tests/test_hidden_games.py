#!/usr/bin/env python3
"""End-to-end tests for the Hide Game option and hidden games persistence in launch.sh."""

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
    make_fake_presenter,
    make_fake_ra_helper,
    write_executable,
)


class SandboxEnv:
    """Reusable temp SD card + userdata environment so multi-session persistence can be tested."""

    def __init__(
        self,
        roms_by_emu: dict[str, list[str]],
        ra_responses: dict | None = None,
        nextui: bool = True,
        ra_enabled: bool = True,
    ) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="hidden_games_test_"))
        self.pak_dir = self.tmpdir / "Random Game.pak"
        self.sdcard = self.tmpdir / "SDCARD"
        self.logs_dir = self.tmpdir / "logs"
        self.userdata = self.tmpdir / "userdata"
        self.state_dir = self.tmpdir / "state"
        self.hidden_file = self.userdata / "Random Game" / "hidden_games.txt"

        for d in [self.pak_dir, self.sdcard / "Roms", self.logs_dir, self.userdata, self.state_dir]:
            d.mkdir(parents=True, exist_ok=True)

        shutil.copy2(REPO_ROOT / "launch.sh", self.pak_dir / "launch.sh")
        (self.pak_dir / "launch.sh").chmod(0o755)

        if nextui:
            settings = self.sdcard / ".userdata" / "shared" / "minuisettings.txt"
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text("wifi=1\nraEnable=1\nraAuthenticated=1\nraUsername=alice\nraToken=tok\n", encoding="utf-8")

        (self.sdcard / ".userdata" / "shared" / ".minui").mkdir(parents=True, exist_ok=True)

        for emu_folder, rom_names in roms_by_emu.items():
            # Extract emu tag inside parentheses, e.g. "Game Boy Advance (GBA)" -> "GBA"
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
        make_fake_presenter(plat_bin / "minui-presenter", self.state_dir)
        make_fake_presenter(plat_bin / "minui-presenter-nextui", self.state_dir)
        make_fake_list(plat_bin / "minui-list", self.state_dir)
        make_fake_list(plat_bin / "minui-list-nextui", self.state_dir)
        for arch in ("arm", "arm64"):
            make_fake_ra_helper(
                self.pak_dir / "bin" / arch / "ra-helper",
                self.state_dir,
                ra_responses or {},
                enabled=ra_enabled,
            )

    def run_session(
        self,
        presenter_actions: list[int],
        list_actions: list[dict],
        shell_cmd: list[str] | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> dict:
        for fname in ("presenter_log.jsonl", "list_log.jsonl", "ra_log.jsonl", "launched.txt"):
            p = self.state_dir / fname
            if p.exists():
                p.unlink()

        (self.state_dir / "presenter_actions.json").write_text(json.dumps(presenter_actions), encoding="utf-8")
        (self.state_dir / "list_actions.json").write_text(json.dumps(list_actions), encoding="utf-8")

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
            "launched": launched,
            "log_text": log_text,
        }

    def cleanup(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def extract_title(preview_msg: str) -> str:
    # First non-empty line of preview message is the ROM alias
    for line in preview_msg.replace("\\n", "\n").splitlines():
        if line.strip():
            return line.strip()
    return ""


def test_hide_game_removes_from_session_and_persists() -> None:
    print("=== Testing Hide Game removes game from current session and persists across runs ===")
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["Alpha (USA).gba", "Beta (Japan).gba", "Gamma (USA).gba"]},
        ra_enabled=False,
    )
    try:
        # Session 1: X -> Hide Game, then Y reroll 6 times, then B quit
        res1 = env.run_session(
            presenter_actions=[5, 4, 4, 4, 4, 4, 4, 2],
            list_actions=[{"rc": 0, "select": "Hide Game"}],
        )
        assert res1["returncode"] == 0, f"Session 1 failed:\n{res1['log_text']}"

        previews1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        assert len(previews1) == 8, f"Expected 8 previews, got {len(previews1)}"

        hidden_title = extract_title(previews1[0]["message"])
        assert hidden_title in {"Alpha", "Beta", "Gamma"}, f"Unexpected initial title: {hidden_title!r}"

        toasts1 = [e["message"] for e in res1["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any(f"Hidden: {hidden_title}" in m for m in toasts1), f"Missing Hidden toast: {toasts1}"

        # Hidden game must never appear in any subsequent preview in Session 1
        after_hide_titles1 = [extract_title(p["message"]) for p in previews1[1:]]
        assert hidden_title not in after_hide_titles1, f"Hidden game {hidden_title!r} reappeared in session 1: {after_hide_titles1}"

        # Check hidden_games.txt format (relative path under Roms/)
        assert env.hidden_file.exists(), "hidden_games.txt was not created"
        hidden_lines = [line for line in env.hidden_file.read_text(encoding="utf-8").splitlines() if line]
        assert len(hidden_lines) == 1, f"Expected 1 hidden entry, got {hidden_lines}"
        assert hidden_lines[0].startswith("Roms/Game Boy Advance (GBA)/"), f"Expected relative Roms/ path, got {hidden_lines[0]!r}"
        assert hidden_title in hidden_lines[0], f"Hidden file entry mismatch: {hidden_lines[0]!r}"

        # Session 2: Y reroll 6 times, then B quit -> hidden game must still never appear
        res2 = env.run_session(presenter_actions=[4, 4, 4, 4, 4, 4, 2], list_actions=[])
        assert res2["returncode"] == 0, f"Session 2 failed:\n{res2['log_text']}"
        previews2 = [e for e in res2["presenter_log"] if e["timeout"] == "0"]
        titles2 = [extract_title(p["message"]) for p in previews2]
        assert len(titles2) == 7
        assert hidden_title not in titles2, f"Hidden game {hidden_title!r} reappeared in session 2: {titles2}"
        print("  PASS (hide removes from session & persists across sessions)")
    finally:
        env.cleanup()


def test_hide_last_remaining_game_exits_cleanly() -> None:
    print("=== Testing hiding the last remaining game shows message and exits cleanly ===")
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["First (USA).gba", "Second (USA).gba"]},
        ra_enabled=False,
    )
    try:
        res = env.run_session(
            presenter_actions=[5, 5],
            list_actions=[
                {"rc": 0, "select": "Hide Game"},
                {"rc": 0, "select": "Hide Game"},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"

        previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(previews) == 2, f"Expected 2 previews before exiting, got {len(previews)}"
        assert extract_title(previews[0]["message"]) != extract_title(previews[1]["message"])

        toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any("All games are hidden." in m for m in toasts), f"Missing 'All games are hidden.' toast: {toasts}"

        hidden_lines = [line for line in env.hidden_file.read_text(encoding="utf-8").splitlines() if line]
        assert sorted(hidden_lines) == [
            "Roms/Game Boy Advance (GBA)/First (USA).gba",
            "Roms/Game Boy Advance (GBA)/Second (USA).gba",
        ], f"Unexpected hidden_games.txt contents: {hidden_lines}"
        print("  PASS (hiding last game exits cleanly)")
    finally:
        env.cleanup()


def test_startup_when_all_games_hidden() -> None:
    print("=== Testing startup when all games are already hidden (quit & clear recovery) ===")
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["OnlyGame (USA).gba"]},
        ra_enabled=False,
    )
    try:
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_text("Roms/Game Boy Advance (GBA)/OnlyGame (USA).gba\n", encoding="utf-8")

        # Session 1: Press B (rc=2) to quit from the "All games are hidden." prompt -> file stays untouched
        res1 = env.run_session(presenter_actions=[2], list_actions=[])
        assert res1["returncode"] == 0, f"Expected clean exit 0, got {res1['returncode']}:\n{res1['log_text']}"

        prompts1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        assert len(prompts1) == 1, f"Expected 1 all-hidden prompt, got {prompts1}"
        assert prompts1[0]["message"] == "All games are hidden."
        assert prompts1[0]["inaction_button"] == "X"
        assert prompts1[0]["inaction_text"] == "CLEAR LIST"
        assert prompts1[0]["inaction_show"] is True
        assert prompts1[0]["cancel_button"] == "B"
        assert env.hidden_file.exists(), "hidden_games.txt should remain when user quits"

        # Session 2: Press X -> cancel combo with B -> press X again -> complete X, Y, A -> lands on OnlyGame -> B quit
        res2 = env.run_session(
            presenter_actions=[5, 2, 5, 0, 0, 0, 2],
            list_actions=[],
        )
        assert res2["returncode"] == 0, f"Recovery session failed:\n{res2['log_text']}"
        assert not env.hidden_file.exists(), "hidden_games.txt should be deleted after clearing"

        interactive2 = [e for e in res2["presenter_log"] if e["timeout"] == "0"]
        # Prompts: all-hidden(X), step1(B), all-hidden(X), step1(X), step2(Y), step3(A), game preview(B)
        assert len(interactive2) == 7, f"Expected 7 interactive screens, got {len(interactive2)}: {interactive2}"
        assert "This will clear 1 game from your list of hidden games, and will make it visible again." in interactive2[3]["message"]
        assert [interactive2[3]["confirm_button"], interactive2[4]["confirm_button"], interactive2[5]["confirm_button"]] == ["X", "Y", "A"]
        assert extract_title(interactive2[6]["message"]) == "OnlyGame"

        toasts2 = [e["message"] for e in res2["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any("Cleared 1 hidden game." in m for m in toasts2), f"Missing cleared toast: {toasts2}"
        print("  PASS (startup when all games hidden: quit & clear recovery)")
    finally:
        env.cleanup()


def test_hide_game_with_active_ra_filter() -> None:
    print("=== Testing Hide Game with active RA filter (remaining RA game, then fallback when last RA hidden) ===")
    roms = ["NoAch (USA).gba", "AchOne (USA).gba", "AchTwo (USA).gba"]
    ra_responses = {
        "NoAch (USA).gba": {"status": "none", "earned": 0, "total": 0},
        "AchOne (USA).gba": {"status": "ok", "earned": 3, "total": 15, "offline_ready": 1},
        "AchTwo (USA).gba": {"status": "ok", "earned": 1, "total": 10, "offline_ready": 1},
    }
    env = SandboxEnv({"Game Boy Advance (GBA)": roms}, ra_responses=ra_responses, ra_enabled=True)
    try:
        # 1) Initial preview -> X -> Filters -> Enable RA filter -> lands on RA game #1
        # 2) RA game #1 -> X -> Hide Game -> rolls RA game #2 (filter stays active!)
        # 3) RA game #2 -> X -> Hide Game -> 0 RA games left -> disables RA filter, shows toast, rolls NoAch!
        # 4) NoAch -> B quit
        res = env.run_session(
            presenter_actions=[5, 5, 5, 2],
            list_actions=[
                {"rc": 0, "select": "Filters"},
                {"rc": 0, "set_options": {"RetroAchievements": "Required"}},
                {"rc": 0, "select": "Hide Game"},
                {"rc": 0, "select": "Hide Game"},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"

        previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(previews) == 4, f"Expected 4 previews, got {len(previews)}: {previews}"

        t1 = extract_title(previews[1]["message"])
        t2 = extract_title(previews[2]["message"])
        t3 = extract_title(previews[3]["message"])

        assert {t1, t2} == {"AchOne", "AchTwo"}, f"Expected both RA games in previews 1 & 2, got {t1!r}, {t2!r}"
        assert t3 == "NoAch", f"Expected fallback to unhidden NoAch after hiding last RA game, got {t3!r}"

        toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any("No games with RetroAchievements found." in m for m in toasts), f"Missing RA exhaustion toast: {toasts}"

        hidden_lines = sorted(line for line in env.hidden_file.read_text(encoding="utf-8").splitlines() if line)
        assert hidden_lines == [
            "Roms/Game Boy Advance (GBA)/AchOne (USA).gba",
            "Roms/Game Boy Advance (GBA)/AchTwo (USA).gba",
        ], f"Unexpected hidden_games.txt: {hidden_lines}"
        print("  PASS (hide with RA filter + fallback when last RA game hidden)")
    finally:
        env.cleanup()


def test_hide_game_with_console_and_ra_filter_and_console_list_refresh() -> None:
    print("=== Testing Hide Game with Console + RA filter and console list refresh ===")
    roms_by_emu = {
        "Game Boy (GB)": ["GBOnly (USA).gb"],
        "Game Boy Advance (GBA)": ["GBAAch (USA).gba", "GBANoAch (USA).gba"],
        "Super Famicom (SFC)": ["AlreadyHidden (Japan).sfc"],
    }
    ra_responses = {
        "GBOnly (USA).gb": {"status": "none", "total": 0},
        "GBAAch (USA).gba": {"status": "ok", "earned": 2, "total": 20, "offline_ready": 1},
        "GBANoAch (USA).gba": {"status": "none", "total": 0},
        "AlreadyHidden (Japan).sfc": {"status": "none", "total": 0},
    }
    env = SandboxEnv(roms_by_emu, ra_responses=ra_responses, ra_enabled=True)
    try:
        # Pre-hide the only SFC ROM so SFC must not appear in Console options at startup
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_text("Roms/Super Famicom (SFC)/AlreadyHidden (Japan).sfc\n", encoding="utf-8")

        # 1) Initial preview -> X -> Filters -> set Console=GBA + RA=Required -> rolls GBAAch
        # 2) GBAAch -> X -> Hide Game -> 0 RA games left in GBA -> disables RA (keeps Console=GBA!) -> rolls GBANoAch
        # 3) GBANoAch -> X -> Hide Game -> 0 GBA games left -> disables Console -> rolls GBOnly
        # 4) GBOnly -> X -> Filters (verify GBA removed from Console options!) -> B -> B -> quit
        res = env.run_session(
            presenter_actions=[5, 5, 5, 5, 2],
            list_actions=[
                {"rc": 0, "select": "Filters"},
                {"rc": 0, "set_options": {"Console": "GBA", "RetroAchievements": "Required"}},
                {"rc": 0, "select": "Hide Game"},
                {"rc": 0, "select": "Hide Game"},
                {"rc": 0, "select": "Filters"},
                {"rc": 2},
                {"rc": 2},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"

        # Startup Console options must exclude SFC (all its games are hidden)
        initial_console_opts = res["list_log"][1]["data"]["items"][0]["options"]
        assert initial_console_opts == ["Any", "GB", "GBA"], f"Expected SFC omitted, got {initial_console_opts}"

        previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(previews) == 5, f"Expected 5 previews, got {len(previews)}: {previews}"
        assert extract_title(previews[1]["message"]) == "GBAAch"
        assert extract_title(previews[2]["message"]) == "GBANoAch"
        assert extract_title(previews[3]["message"]) == "GBOnly"

        toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any("No GBA games with" in m and "RetroAchievements found." in m for m in toasts), f"Missing GBA+RA toast: {toasts}"
        assert any("No GBA games found." in m for m in toasts), f"Missing 'No GBA games found.' toast: {toasts}"

        # After hiding all GBA games, reopening Filters must list only ["Any", "GB"]
        reopened_console_opts = res["list_log"][5]["data"]["items"][0]["options"]
        assert reopened_console_opts == ["Any", "GB"], f"Expected GBA removed after hiding all GBA games, got {reopened_console_opts}"
        print("  PASS (Console + RA filter fallback & console list refresh)")
    finally:
        env.cleanup()


def test_special_chars_and_hand_edited_hidden_file() -> None:
    print("=== Testing special filename characters & hand-edited hidden_games.txt normalization ===")
    special_rom = "Kirby's [Special] $100 & More (Japan) [!].gba"
    pre_hidden_rom = "Other [1] (USA).gba"
    keep_rom = "Normal Game (USA).gba"
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": [special_rom, pre_hidden_rom, keep_rom]},
        ra_enabled=False,
    )
    try:
        # Pre-hide pre_hidden_rom (with leading / + CRLF), include blank line + stale path,
        # and pre-hide keep_rom (with full SDCARD_PATH + NO trailing newline)
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_bytes(
            (
                f"/Roms/Game Boy Advance (GBA)/{pre_hidden_rom}\r\n"
                "\n"
                "Roms/Game Boy Advance (GBA)/Deleted (USA).gba\n"
                f"{env.sdcard}/Roms/Game Boy Advance (GBA)/{keep_rom}"
            ).encode("utf-8")
        )

        # Only special_rom is unhidden -> preview MUST show Kirby's -> hide it -> exits with All games hidden!
        res = env.run_session(
            presenter_actions=[5],
            list_actions=[{"rc": 0, "select": "Hide Game"}],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"
        previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(previews) == 1
        assert "Kirby's" in previews[0]["message"], f"Expected special_rom preview, got {previews[0]}"

        # Verify special_rom was appended on a NEW line (not glued onto previous line without newline)
        lines = env.hidden_file.read_text(encoding="utf-8").splitlines()
        assert lines[-1] == f"Roms/Game Boy Advance (GBA)/{special_rom}", f"Unexpected last line: {lines!r}"
        assert len(lines) == 5, f"Expected 5 lines in hidden_games.txt, got {lines!r}"
        print("  PASS (special chars & hand-edited hidden_games.txt)")
    finally:
        env.cleanup()


def test_same_filename_across_systems_is_scoped() -> None:
    print("=== Testing hiding a ROM only hides that system's file, not same filename in another system ===")
    env = SandboxEnv(
        {
            "Game Boy (GB)": ["Tetris (World).zip"],
            "Nintendo Entertainment System (NES)": ["Tetris (World).zip"],
        },
        ra_enabled=False,
    )
    try:
        # Hide the first system's Tetris -> second preview must be the other system's Tetris -> press A to launch
        res = env.run_session(
            presenter_actions=[5, 0],
            list_actions=[{"rc": 0, "select": "Hide Game"}],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"

        previews = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        assert len(previews) == 2, f"Expected 2 previews, got {len(previews)}"
        assert previews[0]["message"] != previews[1]["message"], f"Expected different systems, got {previews}"
        assert res["launched"].endswith("Tetris (World).zip"), f"Expected other system's Tetris to launch, got {res['launched']!r}"

        hidden_lines = [line for line in env.hidden_file.read_text(encoding="utf-8").splitlines() if line]
        assert len(hidden_lines) == 1
        assert hidden_lines[0] not in res["launched"], "Launched the hidden system's ROM!"
        print("  PASS (same filename across systems is scoped by path)")
    finally:
        env.cleanup()


def test_clear_hidden_games_combo_and_restore() -> None:
    print("=== Testing Clear Hidden Games List warning, X->Y->A combo, START ignore, and ROM/console restore ===")
    env = SandboxEnv(
        {
            "Game Boy (GB)": ["GBGame (USA).gb"],
            "Game Boy Advance (GBA)": ["GBAGame (USA).gba"],
            "Super Famicom (SFC)": ["SFCGame1 (Japan).sfc", "SFCGame2 (Japan).sfc"],
        },
        ra_enabled=False,
    )
    try:
        # Pre-hide both SFC games so SFC is initially missing from Console filter options
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_text(
            "Roms/Super Famicom (SFC)/SFCGame1 (Japan).sfc\n"
            "Roms/Super Famicom (SFC)/SFCGame2 (Japan).sfc\n",
            encoding="utf-8",
        )

        # Flow:
        # 1) Initial preview (GB or GBA) -> X -> More Options (shows Clear Hidden Games List)
        # 2) Select Clear Hidden Games List ->
        #    Step 1: START (rc=6, ignored -> re-shows Step 1), then X (rc=0)
        #    Step 2: Y (rc=0)
        #    Step 3: A (rc=0)
        #    -> clears hidden_games.txt, shows toast "Cleared 2 hidden games.", returns to More Options
        # 3) More Options (Clear Hidden Games List is now gone!) -> Filters -> select Console=SFC -> SEARCH
        # 4) Preview rolls SFCGame1 or SFCGame2 -> B quit
        res = env.run_session(
            presenter_actions=[5, 6, 0, 0, 0, 2],
            list_actions=[
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 0, "select": "Filters"},
                {"rc": 0, "set_options": {"Console": "SFC"}},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"
        assert not env.hidden_file.exists(), "hidden_games.txt should be removed after clearing"

        # Before clear, More Options includes Clear Hidden Games List
        assert res["list_log"][0]["items"] == ["Filters", "Hide Game", "Clear Hidden Games List"]
        # After clear, Clear Hidden Games List disappears from More Options
        assert res["list_log"][1]["items"] == ["Filters", "Hide Game"]
        # SFC is immediately restored in Filters -> Console!
        assert res["list_log"][2]["data"]["items"][0]["options"] == ["Any", "GB", "GBA", "SFC"]

        interactive = [e for e in res["presenter_log"] if e["timeout"] == "0"]
        # [0]=initial preview, [1]=step1(START), [2]=step1(X), [3]=step2(Y), [4]=step3(A), [5]=SFC preview
        assert len(interactive) == 6, f"Expected 6 interactive screens, got {len(interactive)}: {interactive}"

        expected_warning = "This will clear 2 games from your list of hidden games, and will make them visible again."
        step1_a, step1_b, step2, step3 = interactive[1], interactive[2], interactive[3], interactive[4]
        for step_entry in (step1_a, step1_b, step2, step3):
            assert expected_warning in step_entry["message"], f"Missing warning text in {step_entry}"
            assert step_entry["confirm_show"] is True
            assert step_entry["cancel_button"] == "B"
            assert step_entry["cancel_text"] == "CANCEL"
            assert step_entry["cancel_show"] is True
            assert step_entry["action_show"] is False
            assert step_entry["inaction_show"] is False

        assert step1_a["confirm_button"] == "X" and step1_a["confirm_text"] == "STEP 1/3"
        assert "Confirm: [X] > Y > A" in step1_a["message"]
        # START (rc=6) stayed on Step 1
        assert step1_b["confirm_button"] == "X" and step1_b["confirm_text"] == "STEP 1/3"
        assert step2["confirm_button"] == "Y" and step2["confirm_text"] == "STEP 2/3"
        assert "Confirm: X > [Y] > A" in step2["message"]
        assert step3["confirm_button"] == "A" and step3["confirm_text"] == "CLEAR"
        assert "Confirm: X > Y > [A]" in step3["message"]

        toasts = [e["message"] for e in res["presenter_log"] if e["timeout"] not in ("0", "-1")]
        assert any("Cleared 2 hidden games." in m for m in toasts), f"Missing cleared toast: {toasts}"

        # Unhidden SFC game was immediately rolled via Console=SFC filter
        sfc_title = extract_title(interactive[5]["message"])
        assert sfc_title in {"SFCGame1", "SFCGame2"}, f"Expected restored SFC game, got {sfc_title!r}"

        # Next session also sees SFC in Console options and no Clear Hidden Games List option
        res2 = env.run_session(
            presenter_actions=[5, 2],
            list_actions=[
                {"rc": 0, "select": "Filters"},
                {"rc": 2},
                {"rc": 2},
            ],
        )
        assert res2["returncode"] == 0, f"Session 2 failed:\n{res2['log_text']}"
        assert res2["list_log"][0]["items"] == ["Filters", "Hide Game"]
        assert res2["list_log"][1]["data"]["items"][0]["options"] == ["Any", "GB", "GBA", "SFC"]
        print("  PASS (Clear Hidden Games List combo, START ignore, and restore)")
    finally:
        env.cleanup()


def test_clear_hidden_games_cancel_at_each_step() -> None:
    print("=== Testing cancelling Clear Hidden Games List with B at Step 1, Step 2, and Step 3 ===")
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["Visible (USA).gba", "Hidden1 (USA).gba", "Hidden2 (USA).gba"]},
        ra_enabled=False,
    )
    try:
        initial_content = (
            "Roms/Game Boy Advance (GBA)/Hidden1 (USA).gba\n"
            "Roms/Game Boy Advance (GBA)/Hidden2 (USA).gba\n"
        )
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_text(initial_content, encoding="utf-8")

        # Open More Options ->
        # 1) Clear Hidden Games List -> cancel at Step 1 (B)
        # 2) Clear Hidden Games List -> Step 1 (X), cancel at Step 2 (B)
        # 3) Clear Hidden Games List -> Step 1 (X), Step 2 (Y), cancel at Step 3 (B)
        # 4) Back to preview -> reroll twice (must still only show Visible!) -> quit
        res = env.run_session(
            presenter_actions=[
                5,          # open More Options
                2,          # cancel at step 1
                0, 2,       # step 1 ok, cancel at step 2
                0, 0, 2,    # step 1 & 2 ok, cancel at step 3
                4, 4, 2,    # reroll twice on preview, then quit
            ],
            list_actions=[
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 2},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"
        assert env.hidden_file.read_text(encoding="utf-8") == initial_content, "hidden_games.txt must be unchanged after cancel"

        # More Options still shows Clear Hidden Games List on the 4th open
        assert res["list_log"][3]["items"] == ["Filters", "Hide Game", "Clear Hidden Games List"]

        # Verify rerolls never showed hidden games
        previews = [e for e in res["presenter_log"] if e["timeout"] == "0" and e["action_text"] == "REROLL"]
        assert len(previews) == 4, f"Expected 4 game previews, got {len(previews)}"
        assert all(extract_title(p["message"]) == "Visible" for p in previews), f"Hidden game leaked after cancel: {previews}"
        print("  PASS (cancel at Step 1, Step 2, and Step 3 preserves hidden list)")
    finally:
        env.cleanup()


def test_clear_hidden_games_counts_unique_normalized_entries() -> None:
    print("=== Testing Clear Hidden Games List count normalizes duplicates, slashes, CRLF, and blank lines ===")
    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["Keep (USA).gba", "Dup (USA).gba", "Other (USA).gba"]},
        ra_enabled=False,
    )
    try:
        env.hidden_file.parent.mkdir(parents=True, exist_ok=True)
        env.hidden_file.write_bytes(
            (
                "\n"
                "/Roms/Game Boy Advance (GBA)/Dup (USA).gba\r\n"
                f"{env.sdcard}/Roms/Game Boy Advance (GBA)/Dup (USA).gba\n"
                "Roms/Game Boy Advance (GBA)/Dup (USA).gba\n"
                "Roms/Game Boy Advance (GBA)/Other (USA).gba\r\n"
                "\n"
            ).encode("utf-8")
        )

        # Open More Options -> Clear Hidden Games List -> cancel at Step 1 -> back -> quit
        res = env.run_session(
            presenter_actions=[5, 2, 2],
            list_actions=[
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 2},
            ],
        )
        assert res["returncode"] == 0, f"launch.sh failed:\n{res['log_text']}"

        step1_prompts = [e for e in res["presenter_log"] if e["timeout"] == "0" and e["confirm_button"] == "X"]
        assert len(step1_prompts) == 1
        assert (
            "This will clear 2 games from your list of hidden games, and will make them visible again."
            in step1_prompts[0]["message"]
        ), f"Expected normalized count 2, got: {step1_prompts[0]['message']!r}"
        print("  PASS (normalized unique hidden count in warning)")
    finally:
        env.cleanup()


def test_busybox_ash_compatibility() -> None:
    print("=== Testing BusyBox ash/awk/tail/cp compatibility ===")
    busybox_path = shutil.which("busybox")
    if not busybox_path:
        print("  SKIP (busybox not installed)")
        return

    env = SandboxEnv(
        {"Game Boy Advance (GBA)": ["Alpha (USA).gba", "Beta (Japan).gba", "Gamma (USA).gba"]},
        ra_enabled=False,
    )
    try:
        bb_bin = env.tmpdir / "bb_bin"
        bb_bin.mkdir(parents=True, exist_ok=True)
        for applet in ("awk", "sed", "tail", "wc", "tr", "cut", "find", "basename", "dirname", "mkdir", "cp", "mv", "rm"):
            (bb_bin / applet).symlink_to(busybox_path)
        bb_path = f"{bb_bin}:{os.environ.get('PATH', '')}"

        res1 = env.run_session(
            presenter_actions=[5, 4, 4, 2],
            list_actions=[{"rc": 0, "select": "Hide Game"}],
            shell_cmd=[busybox_path, "sh"],
            extra_env={"PATH": bb_path},
        )
        assert res1["returncode"] == 0, f"BusyBox session 1 failed:\n{res1['log_text']}"

        previews1 = [e for e in res1["presenter_log"] if e["timeout"] == "0"]
        hidden_title = extract_title(previews1[0]["message"])
        assert hidden_title not in [extract_title(p["message"]) for p in previews1[1:]]

        # Session 2: verify still hidden, then open More Options -> Clear Hidden Games List -> X, Y, A -> B -> B
        res2 = env.run_session(
            presenter_actions=[4, 5, 0, 0, 0, 2],
            list_actions=[
                {"rc": 0, "select": "Clear Hidden Games List"},
                {"rc": 2},
            ],
            shell_cmd=[busybox_path, "sh"],
            extra_env={"PATH": bb_path},
        )
        assert res2["returncode"] == 0, f"BusyBox session 2 failed:\n{res2['log_text']}"
        previews2 = [e for e in res2["presenter_log"] if e["timeout"] == "0" and e["action_text"] == "REROLL"]
        assert hidden_title not in [extract_title(p["message"]) for p in previews2[:2]]
        assert not env.hidden_file.exists(), "BusyBox clear did not delete hidden_games.txt"
        print("  PASS (BusyBox ash/awk/tail/cp compatibility)")
    finally:
        env.cleanup()


def main() -> int:
    test_hide_game_removes_from_session_and_persists()
    test_hide_last_remaining_game_exits_cleanly()
    test_startup_when_all_games_hidden()
    test_hide_game_with_active_ra_filter()
    test_hide_game_with_console_and_ra_filter_and_console_list_refresh()
    test_special_chars_and_hand_edited_hidden_file()
    test_same_filename_across_systems_is_scoped()
    test_clear_hidden_games_combo_and_restore()
    test_clear_hidden_games_cancel_at_each_step()
    test_clear_hidden_games_counts_unique_normalized_entries()
    test_busybox_ash_compatibility()
    print("\nALL HIDDEN GAMES TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
