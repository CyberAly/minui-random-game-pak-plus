#!/bin/sh
PAK_DIR="$(cd "$(dirname "$0")" && pwd)"
PAK_NAME="$(basename "$PAK_DIR")"
PAK_NAME="${PAK_NAME%.*}"
if [ -z "$PAK_NAME" ]; then
    PAK_NAME="Random Game Plus"
fi

print_usage() {
    cat <<'EOF'
Usage: launch.sh (invoked automatically by MinUI/NextUI on a handheld)

launch.sh is the handheld pak entry point. MinUI/NextUI normally exports the
required environment variables before running it.

To build and deploy this pak to your handheld from a computer, use:
  ./scripts/deploy.sh --help

Required environment variables when running launch.sh manually:
  PLATFORM       Target platform (h700, miyoomini, my282, my355, rg35xxplus, tg5040, tg5050)
  SDCARD_PATH    Path to the SD card root (e.g., /mnt/SDCARD)
  LOGS_PATH      Directory for pak log files (e.g., /mnt/SDCARD/.userdata/tg5040/logs)
  USERDATA_PATH  Directory for pak user data (e.g., /mnt/SDCARD/.userdata/tg5040)

Example:
  PLATFORM=tg5040 \
  SDCARD_PATH=/mnt/SDCARD \
  LOGS_PATH=/mnt/SDCARD/.userdata/tg5040/logs \
  USERDATA_PATH=/mnt/SDCARD/.userdata/tg5040 \
  ./launch.sh
EOF
}

case "${1:-}" in
    -h | --help)
        print_usage
        exit 0
        ;;
esac

MISSING_VARS=""
[ -n "${PLATFORM:-}" ] || MISSING_VARS="${MISSING_VARS:+$MISSING_VARS, }PLATFORM"
[ -n "${SDCARD_PATH:-}" ] || MISSING_VARS="${MISSING_VARS:+$MISSING_VARS, }SDCARD_PATH"
[ -n "${LOGS_PATH:-}" ] || MISSING_VARS="${MISSING_VARS:+$MISSING_VARS, }LOGS_PATH"
[ -n "${USERDATA_PATH:-}" ] || MISSING_VARS="${MISSING_VARS:+$MISSING_VARS, }USERDATA_PATH"

if [ -n "$MISSING_VARS" ]; then
    echo "Error: Missing required MinUI/NextUI environment variable(s): $MISSING_VARS" >&2
    echo "" >&2
    print_usage >&2
    exit 1
fi

if ! mkdir -p "$LOGS_PATH" 2>/dev/null || [ ! -w "$LOGS_PATH" ]; then
    echo "Error: LOGS_PATH ('$LOGS_PATH') is not a writable directory." >&2
    exit 1
fi

set -x

rm -f "$LOGS_PATH/$PAK_NAME.txt"
exec >>"$LOGS_PATH/$PAK_NAME.txt"
exec 2>&1

echo "$0" "$@"
cd "$PAK_DIR" || exit 1
mkdir -p "$USERDATA_PATH/$PAK_NAME"

architecture=arm
if uname -m | grep -q '64'; then
    architecture=arm64
fi

export HOME="$USERDATA_PATH/$PAK_NAME"
export LD_LIBRARY_PATH="$PAK_DIR/lib:$LD_LIBRARY_PATH"
export PATH="$PAK_DIR/bin/$architecture:$PAK_DIR/bin/$PLATFORM:$PAK_DIR/bin:$PATH"

if [ "$DEVICE" = "rgsp" ]; then
    export RGXX_MODEL="RG34xx"
fi

ROM_LIST="/tmp/random_game_roms_$$.txt"
ALL_ROM_LIST="/tmp/random_game_all_roms_$$.txt"
ROM_LIST_TMP="/tmp/random_game_roms_tmp_$$.txt"
CONSOLE_LIST="/tmp/random_game_consoles_$$.txt"
SHUFFLE_LIST="/tmp/random_game_shuffle_$$.txt"
MENU_INPUT="/tmp/random_game_menu_in_$$.txt"
MENU_OUTPUT="/tmp/random_game_menu_out_$$.txt"
PRESENTER_PID=""
PRESENTER_BIN="minui-presenter"
LIST_BIN="minui-list"
HAS_LIST_BIN=0
RA_ENABLED=0
RA_CACHE_DIR="$USERDATA_PATH/$PAK_NAME/ra_cache"
HIDDEN_GAMES_FILE="$USERDATA_PATH/$PAK_NAME/hidden_games.txt"
RESUME_GAME_FILE="$USERDATA_PATH/$PAK_NAME/resume_game.txt"
RA_DISPLAY=""
RA_STATUS=""
RA_TOTAL=0
RA_HAS_ACHIEVEMENTS=0
RA_OFFLINE_READY=0
RA_NEEDS_WIFI=0
FILTER_CONSOLE=""
FILTER_RA_ONLY=0

is_nextui() {
    [ -f "$SDCARD_PATH/.userdata/shared/minuisettings.txt" ]
}

select_presenter() {
    PRESENTER_BIN="minui-presenter"
    if is_nextui && command -v minui-presenter-nextui >/dev/null 2>&1; then
        PRESENTER_BIN="minui-presenter-nextui"
    fi
}

select_list() {
    LIST_BIN="minui-list"
    if is_nextui && command -v minui-list-nextui >/dev/null 2>&1; then
        LIST_BIN="minui-list-nextui"
    fi
}

init_retroachievements() {
    RA_ENABLED=0
    if ! is_nextui; then
        return 0
    fi
    if ! command -v ra-helper >/dev/null 2>&1; then
        echo "ra-helper not found; skipping RetroAchievements display." 1>&2
        return 0
    fi
    if ra-helper check-config --sdcard "$SDCARD_PATH" >/dev/null 2>&1; then
        RA_ENABLED=1
    fi
}

lookup_retroachievements() {
    ROM_FILE="$1"
    EMU_TAG="$2"
    OFFLINE_ONLY="${3:-0}"
    RA_DISPLAY=""
    RA_STATUS=""
    RA_TOTAL=0
    RA_HAS_ACHIEVEMENTS=0
    RA_OFFLINE_READY=0
    RA_NEEDS_WIFI=0

    if [ "$RA_ENABLED" -ne 1 ]; then
        return 0
    fi

    if [ "$OFFLINE_ONLY" -eq 1 ]; then
        ra_out="$(ra-helper lookup \
            --sdcard "$SDCARD_PATH" \
            --cache-dir "$RA_CACHE_DIR" \
            --rom "$ROM_FILE" \
            --emu "$EMU_TAG" \
            --offline-only 2>/dev/null || true)"
    else
        ra_out="$(ra-helper lookup \
            --sdcard "$SDCARD_PATH" \
            --cache-dir "$RA_CACHE_DIR" \
            --rom "$ROM_FILE" \
            --emu "$EMU_TAG" 2>/dev/null || true)"
    fi

    if [ -z "$ra_out" ]; then
        return 0
    fi

    ra_status=""
    ra_earned="0"
    ra_total="0"
    ra_pending="0"
    ra_offline_ready="0"

    while IFS='=' read -r key val; do
        case "$key" in
            status) ra_status="$val" ;;
            earned) ra_earned="$val" ;;
            total) ra_total="$val" ;;
            pending) ra_pending="$val" ;;
            offline_ready) ra_offline_ready="$val" ;;
        esac
    done <<EOF
$ra_out
EOF

    RA_STATUS="$ra_status"
    if [ "$ra_total" -ge 0 ] 2>/dev/null; then
        RA_TOTAL="$ra_total"
    fi

    case "$ra_status" in
        ok)
            if [ "$RA_TOTAL" -ge 1 ] 2>/dev/null; then
                RA_HAS_ACHIEVEMENTS=1
            fi
            if [ "$ra_offline_ready" = "1" ]; then
                RA_OFFLINE_READY=1
                if [ "$ra_pending" -gt 0 ] 2>/dev/null; then
                    RA_DISPLAY="RA: ${ra_earned}/${ra_total}\nRA Offline Ready (${ra_pending} Unsynced)"
                else
                    RA_DISPLAY="RA: ${ra_earned}/${ra_total}\nRA Offline Ready"
                fi
            else
                RA_NEEDS_WIFI=1
                RA_DISPLAY="RA: ${ra_earned}/${ra_total}"
            fi
            ;;
        none)
            RA_DISPLAY="RA None"
            ;;
        incompatible)
            RA_DISPLAY="RA Incompatible ROM"
            ;;
        unsupported)
            RA_DISPLAY="RA Unsupported"
            ;;
        wifi_required)
            if [ "$ra_offline_ready" = "1" ]; then
                RA_OFFLINE_READY=1
            else
                RA_NEEDS_WIFI=1
            fi
            if [ "$RA_TOTAL" -ge 1 ] 2>/dev/null; then
                RA_HAS_ACHIEVEMENTS=1
                RA_DISPLAY="RA: ${ra_total} Achievements"
            else
                RA_DISPLAY="RA: Disconnected"
            fi
            ;;
        auth_invalid)
            echo "RetroAchievements credentials invalid; disabling RA display for this session." 1>&2
            RA_ENABLED=0
            RA_DISPLAY=""
            ;;
        disabled | "")
            RA_DISPLAY=""
            ;;
    esac
}

build_rom_list() {
    ROMS_DIR="$1"
    OUT_FILE="$2"
    : >"$OUT_FILE"

    for emu_dir in "$ROMS_DIR"/*; do
        [ -d "$emu_dir" ] || continue
        emu_folder="$(basename "$emu_dir")"
        case "$emu_folder" in
            *.disabled) continue ;;
        esac

        emu_name="$(get_emu_name "$emu_folder")"
        [ -n "$emu_name" ] || continue
        get_emu_path "$emu_name" >/dev/null || continue

        find "$emu_dir" -type f \
            ! -path '*/.*' \
            ! -path '*/Imgs/*' \
            ! -name '*.txt' \
            ! -name '*.log' \
            ! -name '*.png' \
            ! -name '*.jpg' \
            ! -name '*.jpeg' \
            ! -name '*.bmp' \
            ! -name '*.webp' \
            ! -name '*.xml' \
            ! -name '*.json' \
            ! -name '*.db' \
            ! -name '*.sav' \
            ! -name '*.srm' \
            >>"$OUT_FILE"
    done
}

get_rom_rel_path() {
    rel_path="$1"
    sd_root="${SDCARD_PATH%/}"
    case "$rel_path" in
        "$sd_root"/*)
            rel_path="${rel_path#"$sd_root"/}"
            ;;
    esac
    while [ "${rel_path#/}" != "$rel_path" ]; do
        rel_path="${rel_path#/}"
    done
    printf '%s\n' "$rel_path"
}

is_rom_hidden() {
    target_file="$1"
    if [ ! -f "$HIDDEN_GAMES_FILE" ] || [ ! -s "$HIDDEN_GAMES_FILE" ]; then
        return 1
    fi

    target_rel="$(get_rom_rel_path "$target_file")"
    [ -n "$target_rel" ] || return 1

    SD_ROOT="${SDCARD_PATH%/}" TARGET_REL="$target_rel" awk '
    function norm(p,    sd, prefix) {
        sub(/\r$/, "", p)
        sd = ENVIRON["SD_ROOT"]
        prefix = sd "/"
        if (sd != "" && index(p, prefix) == 1) {
            p = substr(p, length(prefix) + 1)
        }
        while (substr(p, 1, 1) == "/") {
            p = substr(p, 2)
        }
        return p
    }
    BEGIN {
        target = ENVIRON["TARGET_REL"]
        found = 0
    }
    {
        if (norm($0) == target) {
            found = 1
            exit 0
        }
    }
    END {
        exit (found ? 0 : 1)
    }' "$HIDDEN_GAMES_FILE"
}

filter_hidden_roms() {
    list_file="$1"
    if [ ! -f "$HIDDEN_GAMES_FILE" ] || [ ! -s "$HIDDEN_GAMES_FILE" ]; then
        return 0
    fi

    SD_ROOT="${SDCARD_PATH%/}" awk '
    function norm(p,    sd, prefix) {
        sub(/\r$/, "", p)
        sd = ENVIRON["SD_ROOT"]
        prefix = sd "/"
        if (sd != "" && index(p, prefix) == 1) {
            p = substr(p, length(prefix) + 1)
        }
        while (substr(p, 1, 1) == "/") {
            p = substr(p, 2)
        }
        return p
    }
    NR == FNR {
        key = norm($0)
        if (key != "") {
            hidden[key] = 1
        }
        next
    }
    {
        if (!(norm($0) in hidden)) {
            print $0
        }
    }' "$HIDDEN_GAMES_FILE" "$list_file" >"$ROM_LIST_TMP" || return 1
    mv "$ROM_LIST_TMP" "$list_file"
}

remove_rom_from_list() {
    list_file="$1"
    target_file="$2"
    [ -f "$list_file" ] || return 0

    TARGET_ROM="$target_file" awk '
    BEGIN {
        target = ENVIRON["TARGET_ROM"]
    }
    $0 != target {
        print $0
    }' "$list_file" >"$ROM_LIST_TMP" || return 1
    mv "$ROM_LIST_TMP" "$list_file"
}

hide_game() {
    target_file="$1"
    [ -n "$target_file" ] || return 1

    rel_path="$(get_rom_rel_path "$target_file")"
    [ -n "$rel_path" ] || return 1

    mkdir -p "$(dirname "$HIDDEN_GAMES_FILE")" || return 1
    if ! is_rom_hidden "$target_file"; then
        if [ -s "$HIDDEN_GAMES_FILE" ] && [ -n "$(tail -c 1 "$HIDDEN_GAMES_FILE" 2>/dev/null)" ]; then
            printf '\n' >>"$HIDDEN_GAMES_FILE" || return 1
        fi
        printf '%s\n' "$rel_path" >>"$HIDDEN_GAMES_FILE" || return 1
    fi

    remove_rom_from_list "$ROM_LIST" "$target_file" || return 1
    TOTAL="$(wc -l <"$ROM_LIST" | tr -d '[:space:]')"
    if [ -z "$TOTAL" ]; then
        TOTAL=0
    fi
    build_console_list "$ROM_LIST" "$CONSOLE_LIST"
    return 0
}

count_hidden_games() {
    if [ ! -f "$HIDDEN_GAMES_FILE" ] || [ ! -s "$HIDDEN_GAMES_FILE" ]; then
        echo "0"
        return 0
    fi

    SD_ROOT="${SDCARD_PATH%/}" awk '
    function norm(p,    sd, prefix) {
        sub(/\r$/, "", p)
        sd = ENVIRON["SD_ROOT"]
        prefix = sd "/"
        if (sd != "" && index(p, prefix) == 1) {
            p = substr(p, length(prefix) + 1)
        }
        while (substr(p, 1, 1) == "/") {
            p = substr(p, 2)
        }
        return p
    }
    {
        key = norm($0)
        if (key != "" && !seen[key]++) {
            count++
        }
    }
    END {
        print count + 0
    }' "$HIDDEN_GAMES_FILE"
}

clear_hidden_games() {
    if [ -f "$HIDDEN_GAMES_FILE" ]; then
        rm -f "$HIDDEN_GAMES_FILE" || return 1
    fi
    if [ -f "$ALL_ROM_LIST" ]; then
        cp "$ALL_ROM_LIST" "$ROM_LIST" || return 1
    else
        build_rom_list "$SDCARD_PATH/Roms" "$ROM_LIST" || return 1
    fi
    TOTAL="$(wc -l <"$ROM_LIST" | tr -d '[:space:]')"
    if [ -z "$TOTAL" ]; then
        TOTAL=0
    fi
    build_console_list "$ROM_LIST" "$CONSOLE_LIST"
    PREV_INDEX=""
    return 0
}

show_cleared_hidden_games_toast() {
    cleared_count="$1"
    if [ "$cleared_count" -eq 1 ]; then
        show_message "Cleared 1 hidden game." 2
    else
        show_message "Cleared ${cleared_count} hidden games." 2
    fi
}

confirm_clear_hidden_games() {
    hidden_count="$1"
    if [ "$hidden_count" -eq 1 ]; then
        warning_msg="This will clear 1 game from your list of hidden games, and will make it visible again."
    else
        warning_msg="This will clear ${hidden_count} games from your list of hidden games, and will make them visible again."
    fi

    step=1
    while [ "$step" -le 3 ]; do
        case "$step" in
            1)
                step_btn="X"
                step_btn_text="STEP 1/3"
                step_progress="Confirm: [X] > Y > A"
                ;;
            2)
                step_btn="Y"
                step_btn_text="STEP 2/3"
                step_progress="Confirm: X > [Y] > A"
                ;;
            3)
                step_btn="A"
                step_btn_text="CLEAR"
                step_progress="Confirm: X > Y > [A]"
                ;;
        esac

        stop_presenter
        "$PRESENTER_BIN" \
            --message "${warning_msg}\n\n${step_progress}" \
            --message-alignment middle \
            --confirm-button "$step_btn" --confirm-text "$step_btn_text" --confirm-show \
            --cancel-button B --cancel-text "CANCEL" --cancel-show \
            --timeout 0
        prompt_rc=$?

        case "$prompt_rc" in
            0)
                step=$((step + 1))
                ;;
            6)
                # Ignore START button; stay on current confirmation step
                ;;
            2)
                return 2
                ;;
            3 | 130 | 143)
                return "$prompt_rc"
                ;;
            *)
                return 2
                ;;
        esac
    done

    return 0
}

is_nextui_wifi_enabled() {
    settings_file="$SDCARD_PATH/.userdata/shared/minuisettings.txt"
    [ -f "$settings_file" ] || return 1

    awk '
    BEGIN { enabled = 0 }
    {
        sub(/\r$/, "")
        if ($0 ~ /^wifi=/) {
            val = substr($0, 6)
            sub(/[[:space:]]*$/, "", val)
            if (val == "1" || tolower(val) == "true") {
                enabled = 1
            } else {
                enabled = 0
            }
        }
    }
    END { exit (enabled ? 0 : 1) }
    ' "$settings_file"
}

is_internet_connected() {
    check_url="${RA_API_URL:-https://retroachievements.org/dorequest.php}"
    if ! command -v curl >/dev/null 2>&1; then
        return 1
    fi
    curl -s -k -o /dev/null --connect-timeout 3 -m 5 --head "$check_url" >/dev/null 2>&1
}

confirm_offline_play() {
    warning_msg="${1:-You are not connected to the internet. You will need to connect during your first launch to download the achievements list, or you won't be able to earn achievements. Play anyway?}"
    while true; do
        stop_presenter
        "$PRESENTER_BIN" \
            --message "$warning_msg" \
            --message-alignment middle \
            --show-hardware-group \
            --confirm-button A --confirm-text "PLAY" --confirm-show \
            --cancel-button B --cancel-text "EXIT" --cancel-show \
            --timeout 0
        prompt_rc=$?

        case "$prompt_rc" in
            0)
                return 0
                ;;
            2)
                return 2
                ;;
            6)
                # Ignore START button; stay on warning prompt
                ;;
            *)
                return 3
                ;;
        esac
    done
}

save_resume_game() {
    target_file="$1"
    [ -n "$target_file" ] || return 1

    rel_path="$(get_rom_rel_path "$target_file")"
    [ -n "$rel_path" ] || return 1

    mkdir -p "$(dirname "$RESUME_GAME_FILE")" || return 1
    tmp_resume="${RESUME_GAME_FILE}.tmp.$$"
    if {
        printf 'rom=%s\n' "$rel_path"
        if [ -n "$FILTER_CONSOLE" ]; then
            printf 'filter_console=%s\n' "$FILTER_CONSOLE"
        fi
        if [ "$FILTER_RA_ONLY" -eq 1 ]; then
            printf 'filter_ra_only=1\n'
        fi
    } >"$tmp_resume"; then
        mv "$tmp_resume" "$RESUME_GAME_FILE"
    else
        rm -f "$tmp_resume"
        return 1
    fi
}

restore_resume_game() {
    if [ ! -f "$RESUME_GAME_FILE" ]; then
        return 1
    fi
    if [ ! -s "$RESUME_GAME_FILE" ]; then
        rm -f "$RESUME_GAME_FILE"
        return 1
    fi

    resume_rom=""
    resume_console=""
    resume_ra_only="0"
    while IFS= read -r line || [ -n "$line" ]; do
        line="$(printf '%s' "$line" | tr -d '\r')"
        case "$line" in
            rom=*) resume_rom="${line#rom=}" ;;
            filter_console=*) resume_console="${line#filter_console=}" ;;
            filter_ra_only=*) resume_ra_only="${line#filter_ra_only=}" ;;
        esac
    done <"$RESUME_GAME_FILE"

    rm -f "$RESUME_GAME_FILE"

    [ -n "$resume_rom" ] || return 1
    resume_rel="$(get_rom_rel_path "$resume_rom")"
    [ -n "$resume_rel" ] || return 1

    match_info="$(SD_ROOT="${SDCARD_PATH%/}" TARGET_REL="$resume_rel" awk '
    function norm(p,    sd, prefix) {
        sub(/\r$/, "", p)
        sd = ENVIRON["SD_ROOT"]
        prefix = sd "/"
        if (sd != "" && index(p, prefix) == 1) {
            p = substr(p, length(prefix) + 1)
        }
        while (substr(p, 1, 1) == "/") {
            p = substr(p, 2)
        }
        return p
    }
    BEGIN {
        target = ENVIRON["TARGET_REL"]
    }
    {
        if (norm($0) == target) {
            printf "%d\t%s\n", NR, $0
            exit 0
        }
    }' "$ROM_LIST")"

    [ -n "$match_info" ] || return 1

    tab_char="$(printf '\t')"
    cand_index="${match_info%%"$tab_char"*}"
    cand_file="${match_info#*"$tab_char"}"

    [ -f "$cand_file" ] || return 1

    cand_emu_folder="$(get_emu_folder "$cand_file")"
    cand_emu_name="$(get_emu_name "$cand_emu_folder")"
    cand_emu_path="$(get_emu_path "$cand_emu_name" || true)"
    [ -n "$cand_emu_path" ] || return 1

    PREV_INDEX="$cand_index"
    FILE="$cand_file"
    EMU_FOLDER="$cand_emu_folder"
    EMU_NAME="$cand_emu_name"
    EMU_PATH="$cand_emu_path"
    ROM_ALIAS="$(get_rom_alias "$FILE")"
    SYSTEM_NAME="$(get_system_name "$EMU_FOLDER")"
    COVER_ART="$(get_cover_art "$FILE" || true)"
    lookup_retroachievements "$FILE" "$EMU_NAME"

    if [ -n "$resume_console" ] && [ "$(get_console_option_index "$resume_console")" -gt 0 ] 2>/dev/null; then
        FILTER_CONSOLE="$resume_console"
    fi
    if [ "$resume_ra_only" = "1" ] && [ "$RA_ENABLED" -eq 1 ]; then
        FILTER_RA_ONLY=1
    fi

    return 0
}

get_random_number() {
    roll_seed="${1:-0}"
    num=""
    if [ -r /dev/urandom ]; then
        bytes=""
        if command -v od >/dev/null 2>&1; then
            bytes="$(dd if=/dev/urandom bs=3 count=1 2>/dev/null | od -An -tu1 2>/dev/null)"
        fi
        if [ -z "$bytes" ] && command -v hexdump >/dev/null 2>&1; then
            bytes="$(dd if=/dev/urandom bs=3 count=1 2>/dev/null | hexdump -v -e '3/1 "%u "' 2>/dev/null)"
        fi
        if [ -n "$bytes" ]; then
            # shellcheck disable=SC2086
            set -- $bytes
            if [ $# -eq 3 ]; then
                num="$((($1 * 65536) + ($2 * 256) + $3))"
            fi
        fi
    fi

    if [ -z "$num" ]; then
        num="$((($(date +%s) * 1103515245 + $$ + roll_seed * 12345) & 2147483647))"
    fi

    echo "$num"
}

pick_random_index() {
    total="$1"
    prev_index="$2"
    roll_seed="$3"

    r="$(($(get_random_number "$roll_seed") % total + 1))"
    if [ "$total" -gt 1 ] && [ "$r" = "$prev_index" ]; then
        r="$((r % total + 1))"
    fi
    echo "$r"
}

get_rom_at_index() {
    list_file="$1"
    index="$2"
    sed -n "${index}p;${index}q" "$list_file"
}

add_game_to_recents() {
    FILEPATH="$1" GAME_ALIAS="$2"

    FILEPATH="${FILEPATH#"$SDCARD_PATH/"}"
    RECENTS="$SDCARD_PATH/.userdata/shared/.minui/recent.txt"
    if [ -f "$RECENTS" ]; then
        sed -i "#/$FILEPATH\t$GAME_ALIAS#d" "$RECENTS"
    fi

    rm -f "/tmp/recent.txt"
    touch "/tmp/recent.txt"
    printf "%s\t%s\n" "/$FILEPATH" "$GAME_ALIAS" >"/tmp/recent.txt"
    if [ -f "$RECENTS" ]; then
        cat "$RECENTS" >>"/tmp/recent.txt"
    fi
    mv "/tmp/recent.txt" "$RECENTS"
}

get_rom_alias() {
    FILEPATH="$1"
    rom_dir="$(dirname "$FILEPATH")"
    filename="$(basename "$FILEPATH")"

    if [ -f "$rom_dir/map.txt" ]; then
        mapped="$(awk -F '\t' -v f="$filename" '$1 == f { print $2; exit }' "$rom_dir/map.txt" | tr -d '\r')"
        if [ -n "$mapped" ]; then
            echo "$mapped"
            return
        fi
    fi

    filename="${filename%.*}"
    filename="$(echo "$filename" | sed 's/([^)]*)//g' | sed 's/\[[^]]*\]//g' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    echo "$filename"
}

get_emu_folder() {
    FILEPATH="$1"
    ROMS="$SDCARD_PATH/Roms"

    echo "${FILEPATH#"$ROMS/"}" | cut -d'/' -f1
}

get_emu_name() {
    EMU_FOLDER="$1"

    echo "$EMU_FOLDER" | sed 's/.*(\([^)]*\)).*/\1/'
}

get_system_name() {
    EMU_FOLDER="$1"
    name="$(echo "$EMU_FOLDER" | sed 's/^[0-9][0-9]*)[[:space:]]*//' | sed 's/[[:space:]]*([^)]*)//g' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    if [ -z "$name" ]; then
        get_emu_name "$EMU_FOLDER"
    else
        echo "$name"
    fi
}

get_emu_path() {
    EMU_NAME="$1"
    platform_emu="$SDCARD_PATH/Emus/$PLATFORM/${EMU_NAME}.pak/launch.sh"
    if [ -f "$platform_emu" ]; then
        echo "$platform_emu"
        return
    fi

    pak_emu="$SDCARD_PATH/.system/$PLATFORM/paks/Emus/${EMU_NAME}.pak/launch.sh"
    if [ -f "$pak_emu" ]; then
        echo "$pak_emu"
        return
    fi

    return 1
}

get_cover_art() {
    FILEPATH="$1"
    rom_dir="$(dirname "$FILEPATH")"
    rom_file="$(basename "$FILEPATH")"
    rom_base="${rom_file%.*}"
    parent_dir="$(dirname "$rom_dir")"

    for candidate in \
        "$rom_dir/.media/${rom_base}.png" \
        "$rom_dir/.media/${rom_base}.jpg" \
        "$rom_dir/.media/${rom_base}.jpeg" \
        "$rom_dir/.media/${rom_file}.png" \
        "$rom_dir/Imgs/${rom_base}.png" \
        "$rom_dir/Imgs/${rom_base}.jpg" \
        "$parent_dir/.media/${rom_base}.png" \
        "$parent_dir/.media/${rom_base}.jpg"; do
        if [ -f "$candidate" ]; then
            echo "$candidate"
            return 0
        fi
    done

    return 1
}

stop_presenter() {
    if [ -n "$PRESENTER_PID" ]; then
        kill "$PRESENTER_PID" >/dev/null 2>&1 || true
        wait "$PRESENTER_PID" 2>/dev/null || true
        PRESENTER_PID=""
    fi
    killall minui-presenter minui-presenter-nextui >/dev/null 2>&1 || true
}

show_message() {
    message="$1"
    seconds="$2"

    if [ -z "$seconds" ]; then
        seconds="forever"
    fi

    stop_presenter
    echo "$message" 1>&2
    if [ "$seconds" = "forever" ]; then
        "$PRESENTER_BIN" --message "$message" --timeout -1 &
        PRESENTER_PID=$!
    else
        "$PRESENTER_BIN" --message "$message" --timeout "$seconds"
    fi
}

active_filter_count() {
    count=0
    if [ -n "$FILTER_CONSOLE" ]; then
        count=$((count + 1))
    fi
    if [ "$FILTER_RA_ONLY" -eq 1 ]; then
        count=$((count + 1))
    fi
    echo "$count"
}

has_active_filters() {
    [ "$(active_filter_count)" -gt 0 ]
}

clear_all_filters() {
    FILTER_CONSOLE=""
    FILTER_RA_ONLY=0
}

build_console_list() {
    rom_list="$1"
    out_file="$2"
    roms_prefix="$SDCARD_PATH/Roms/"

    awk -v prefix="$roms_prefix" '
    {
        path = $0
        if (index(path, prefix) == 1) {
            rel = substr(path, length(prefix) + 1)
            slash = index(rel, "/")
            folder = (slash > 0) ? substr(rel, 1, slash - 1) : rel
            rest = folder
            tag = ""
            while (match(rest, /\([^)]*\)/)) {
                tag = substr(rest, RSTART + 1, RLENGTH - 2)
                rest = substr(rest, RSTART + RLENGTH)
            }
            if (tag != "" && !seen[tag]++) {
                print tag
            }
        }
    }' "$rom_list" | sort >"$out_file"
}

get_console_option_index() {
    target="$1"
    if [ -z "$target" ] || [ ! -f "$CONSOLE_LIST" ]; then
        echo "0"
        return 0
    fi
    idx="$(awk -v t="$target" '$0 == t { print NR; exit }' "$CONSOLE_LIST")"
    if [ -n "$idx" ]; then
        echo "$idx"
    else
        echo "0"
    fi
}

get_console_at_option_index() {
    idx="$1"
    if [ -z "$idx" ] || [ "$idx" -le 0 ] 2>/dev/null || [ ! -f "$CONSOLE_LIST" ]; then
        echo ""
        return 0
    fi
    sed -n "${idx}p;${idx}q" "$CONSOLE_LIST"
}

json_escape() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

read_state_selected_index() {
    state_file="$1"
    target_name="$2"

    awk -v target="$target_name" '
    {
        s = $0
        gsub(/[{},]/, "\n", s)
        n = split(s, parts, "\n")
        for (i = 1; i <= n; i++) {
            p = parts[i]
            if (match(p, /"name"[[:space:]]*:[[:space:]]*"[^"]*"/)) {
                seg = substr(p, RSTART, RLENGTH)
                sub(/^"name"[[:space:]]*:[[:space:]]*"/, "", seg)
                sub(/"$/, "", seg)
                cur_name = seg
            } else if (cur_name == target && match(p, /"selected"[[:space:]]*:[[:space:]]*[0-9]+/)) {
                seg = substr(p, RSTART, RLENGTH)
                sub(/^"selected"[[:space:]]*:[[:space:]]*/, "", seg)
                print seg
                exit
            }
        }
    }' "$state_file"
}

# Hook for static/metadata filters (console, genre, hidden games, etc.)
# evaluated before running heavier lookups such as RetroAchievements hashing/API calls.
rom_matches_static_filters() {
    _cand_file="$1"
    _cand_emu_folder="$2"
    _cand_emu_name="$3"
    if [ -n "$FILTER_CONSOLE" ] && [ "$_cand_emu_name" != "$FILTER_CONSOLE" ]; then
        return 1
    fi
    return 0
}

build_shuffled_rom_list() {
    src_file="$1"
    prev_file="$2"
    seed="$3"
    out_file="$4"
    console_filter="${5:-}"
    roms_prefix="$SDCARD_PATH/Roms/"

    awk -v prev="$prev_file" -v seed="$seed" -v cfilter="$console_filter" -v prefix="$roms_prefix" '
    {
        if (cfilter != "") {
            path = $0
            if (index(path, prefix) != 1) next
            rel = substr(path, length(prefix) + 1)
            slash = index(rel, "/")
            folder = (slash > 0) ? substr(rel, 1, slash - 1) : rel
            rest = folder
            tag = ""
            while (match(rest, /\([^)]*\)/)) {
                tag = substr(rest, RSTART + 1, RLENGTH - 2)
                rest = substr(rest, RSTART + RLENGTH)
            }
            if (tag != cfilter) next
        }
        lines[++n] = $0
    }
    END {
        srand(seed)
        for (i = n; i > 1; i--) {
            j = int(rand() * i) + 1
            tmp = lines[i]; lines[i] = lines[j]; lines[j] = tmp
        }
        has_prev = 0
        for (i = 1; i <= n; i++) {
            if (prev != "" && lines[i] == prev && n > 1) {
                has_prev = 1
            } else {
                print lines[i]
            }
        }
        if (has_prev) {
            print prev
        }
    }' "$src_file" >"$out_file"
}

show_preview() {
    TITLE="$1"
    SYSTEM="$2"
    COVER_ART="$3"
    RA_INFO="$4"

    stop_presenter

    MESSAGE="${TITLE}\n${SYSTEM}"
    if [ -n "$RA_INFO" ]; then
        MESSAGE="${MESSAGE}\n${RA_INFO}"
    fi

    if [ -n "$COVER_ART" ]; then
        if [ "$RA_ENABLED" -eq 1 ]; then
            # Offset top-aligned message by one row so it clears the top-right hardware bar
            set -- \
                --message "\n${MESSAGE}" \
                --message-alignment top \
                --background-image "$COVER_ART" \
                --show-pill \
                --show-hardware-group
        else
            set -- \
                --message "$MESSAGE" \
                --message-alignment top \
                --background-image "$COVER_ART" \
                --show-pill
        fi
    else
        if [ "$RA_ENABLED" -eq 1 ]; then
            set -- \
                --message "$MESSAGE" \
                --message-alignment middle \
                --show-hardware-group
        else
            set -- \
                --message "$MESSAGE" \
                --message-alignment middle
        fi
    fi

    if [ "$HAS_LIST_BIN" -eq 1 ]; then
        set -- "$@" --inaction-button X --inaction-text "OPTIONS" --inaction-show
    fi

    "$PRESENTER_BIN" "$@" \
        --confirm-button A --confirm-text "PLAY" --confirm-show \
        --action-button Y --action-text "REROLL" --action-show \
        --cancel-button B --cancel-text "QUIT" --cancel-show \
        --timeout 0
}

run_menu() {
    menu_title="$1"
    menu_file="$2"
    out_file="$3"

    : >"$out_file"
    stop_presenter

    "$LIST_BIN" \
        --file "$menu_file" \
        --format text \
        --title "$menu_title" \
        --write-location "$out_file" \
        --confirm-button A --confirm-text "SELECT" \
        --cancel-button B --cancel-text "BACK" \
        --scroll-method pong \
        --disable-auto-sleep
}

write_filters_menu_json() {
    draft_console="$1"
    draft_ra="$2"
    out_json="$3"

    console_idx="$(get_console_option_index "$draft_console")"
    ra_idx="0"
    if [ "$draft_ra" -eq 1 ]; then
        ra_idx="1"
    fi

    {
        printf '{\n'
        printf '  "selected": 0,\n'
        printf '  "items": [\n'
        printf '    {\n'
        printf '      "name": "Console",\n'
        printf '      "selected": %s,\n' "$console_idx"
        printf '      "options": ["Any"'
        if [ -f "$CONSOLE_LIST" ]; then
            while IFS= read -r ctag; do
                [ -n "$ctag" ] || continue
                printf ', "%s"' "$(json_escape "$ctag")"
            done <"$CONSOLE_LIST"
        fi
        printf '],\n'
        printf '      "features": { "draw_arrows": true }\n'
        printf '    }'
        if [ "$RA_ENABLED" -eq 1 ]; then
            printf ',\n'
            printf '    {\n'
            printf '      "name": "RetroAchievements",\n'
            printf '      "selected": %s,\n' "$ra_idx"
            printf '      "options": ["Any", "Required"],\n'
            printf '      "features": { "draw_arrows": true }\n'
            printf '    }'
        fi
        # Future filter types (genre, etc.) can be appended here as option items.
        printf '\n  ]\n'
        printf '}\n'
    } >"$out_json"
}

run_filters_menu() {
    menu_file="$1"
    out_file="$2"

    : >"$out_file"
    stop_presenter

    "$LIST_BIN" \
        --file "$menu_file" \
        --format json \
        --title "Filters" \
        --write-location "$out_file" \
        --write-value state \
        --always-show-confirm \
        --confirm-button A --confirm-text "SEARCH" \
        --cancel-button B --cancel-text "BACK" \
        --action-button Y --action-text "RESET" \
        --scroll-method pong \
        --disable-auto-sleep
}

show_filters_menu() {
    draft_console="$FILTER_CONSOLE"
    draft_ra="$FILTER_RA_ONLY"

    while true; do
        write_filters_menu_json "$draft_console" "$draft_ra" "$MENU_INPUT"

        run_filters_menu "$MENU_INPUT" "$MENU_OUTPUT"
        menu_rc=$?

        case "$menu_rc" in
            0)
                sel_console_idx="$(read_state_selected_index "$MENU_OUTPUT" "Console")"
                FILTER_CONSOLE="$(get_console_at_option_index "${sel_console_idx:-0}")"

                if [ "$RA_ENABLED" -eq 1 ]; then
                    sel_ra_idx="$(read_state_selected_index "$MENU_OUTPUT" "RetroAchievements")"
                    if [ "$sel_ra_idx" = "1" ]; then
                        FILTER_RA_ONLY=1
                    else
                        FILTER_RA_ONLY=0
                    fi
                else
                    FILTER_RA_ONLY=0
                fi
                return 0
                ;;
            4)
                # Y (RESET): reset draft selections back to Any and redraw Filters
                draft_console=""
                draft_ra=0
                continue
                ;;
            2)
                return 2
                ;;
            3 | 130 | 143)
                return "$menu_rc"
                ;;
            *)
                return 2
                ;;
        esac
    done
}

show_more_options_menu() {
    while true; do
        : >"$MENU_INPUT"
        active_count="$(active_filter_count)"
        if [ "$active_count" -gt 0 ]; then
            printf 'Filters (%s Active)\n' "$active_count" >>"$MENU_INPUT"
        else
            printf '%s\n' "Filters" >>"$MENU_INPUT"
        fi
        if [ -n "$FILE" ]; then
            printf '%s\n' "Hide Game" >>"$MENU_INPUT"
        fi
        hidden_count="$(count_hidden_games)"
        if [ "$hidden_count" -gt 0 ]; then
            printf '%s\n' "Clear Hidden Games List" >>"$MENU_INPUT"
        fi

        run_menu "More Options" "$MENU_INPUT" "$MENU_OUTPUT"
        menu_rc=$?

        case "$menu_rc" in
            0)
                selection="$(tr -d '\r\n' <"$MENU_OUTPUT")"
                case "$selection" in
                    Filters | "Filters ("*)
                        show_filters_menu
                        sub_rc=$?
                        case "$sub_rc" in
                            0)
                                return 0
                                ;;
                            2)
                                continue
                                ;;
                            3 | 130 | 143)
                                return "$sub_rc"
                                ;;
                        esac
                        ;;
                    "Hide Game")
                        if hide_game "$FILE"; then
                            hidden_title="$ROM_ALIAS"
                            FILE=""
                            EMU_FOLDER=""
                            EMU_NAME=""
                            EMU_PATH=""
                            ROM_ALIAS=""
                            SYSTEM_NAME=""
                            COVER_ART=""
                            RA_DISPLAY=""
                            RA_STATUS=""
                            RA_TOTAL=0
                            RA_HAS_ACHIEVEMENTS=0
                            RA_OFFLINE_READY=0
                            RA_NEEDS_WIFI=0
                            PREV_INDEX=""
                            if [ "$TOTAL" -eq 0 ]; then
                                show_message "Hidden: ${hidden_title}\nAll games are hidden." 3
                            else
                                show_message "Hidden: ${hidden_title}" 1
                            fi
                            return 0
                        else
                            show_message "Could not hide this game." 2
                        fi
                        ;;
                    "Clear Hidden Games List")
                        hidden_count="$(count_hidden_games)"
                        if [ "$hidden_count" -le 0 ]; then
                            show_message "Hidden games list is already empty." 2
                            continue
                        fi
                        confirm_clear_hidden_games "$hidden_count"
                        confirm_rc=$?
                        case "$confirm_rc" in
                            0)
                                if clear_hidden_games; then
                                    show_cleared_hidden_games_toast "$hidden_count"
                                else
                                    show_message "Could not clear hidden games list." 2
                                fi
                                ;;
                            2)
                                continue
                                ;;
                            3 | 130 | 143)
                                return "$confirm_rc"
                                ;;
                        esac
                        ;;
                esac
                ;;
            2)
                return 2
                ;;
            3 | 130 | 143)
                return "$menu_rc"
                ;;
            *)
                return 2
                ;;
        esac
    done
}

roll_random_game() {
    if ! has_active_filters; then
        ROLL_COUNTER=$((ROLL_COUNTER + 1))
        INDEX="$(pick_random_index "$TOTAL" "$PREV_INDEX" "$ROLL_COUNTER")"
        CAND_FILE="$(get_rom_at_index "$ROM_LIST" "$INDEX")"
        if [ "$TOTAL" -gt 1 ] && [ "$CAND_FILE" = "$FILE" ]; then
            INDEX="$((INDEX % TOTAL + 1))"
            CAND_FILE="$(get_rom_at_index "$ROM_LIST" "$INDEX")"
        fi

        CAND_EMU_FOLDER="$(get_emu_folder "$CAND_FILE")"
        CAND_EMU_NAME="$(get_emu_name "$CAND_EMU_FOLDER")"
        CAND_EMU_PATH="$(get_emu_path "$CAND_EMU_NAME")"
        if [ -z "$CAND_EMU_PATH" ]; then
            show_message "Could not find an emulator for this game." 2
            return 1
        fi

        PREV_INDEX="$INDEX"
        FILE="$CAND_FILE"
        EMU_FOLDER="$CAND_EMU_FOLDER"
        EMU_NAME="$CAND_EMU_NAME"
        EMU_PATH="$CAND_EMU_PATH"
        ROM_ALIAS="$(get_rom_alias "$FILE")"
        SYSTEM_NAME="$(get_system_name "$EMU_FOLDER")"
        COVER_ART="$(get_cover_art "$FILE" || true)"
        lookup_retroachievements "$FILE" "$EMU_NAME"
        return 0
    fi

    SAVED_RA_DISPLAY="$RA_DISPLAY"
    SAVED_RA_STATUS="$RA_STATUS"
    SAVED_RA_TOTAL="$RA_TOTAL"
    SAVED_RA_HAS_ACHIEVEMENTS="$RA_HAS_ACHIEVEMENTS"
    SAVED_RA_OFFLINE_READY="$RA_OFFLINE_READY"
    SAVED_RA_NEEDS_WIFI="$RA_NEEDS_WIFI"
    if [ -n "$FILTER_CONSOLE" ] && [ "$FILTER_RA_ONLY" -eq 1 ]; then
        show_message "Finding a ${FILTER_CONSOLE} game with RetroAchievements..."
    elif [ "$FILTER_RA_ONLY" -eq 1 ]; then
        show_message "Finding a game with RetroAchievements..."
    elif [ -n "$FILTER_CONSOLE" ]; then
        show_message "Finding a random ${FILTER_CONSOLE} game..."
    else
        show_message "Finding a matching game..."
    fi

    ROLL_COUNTER=$((ROLL_COUNTER + 1))
    SHUFFLE_SEED="$(get_random_number "$ROLL_COUNTER")"
    build_shuffled_rom_list "$ROM_LIST" "$FILE" "$SHUFFLE_SEED" "$SHUFFLE_LIST" "$FILTER_CONSOLE"

    FOUND=0
    CONSECUTIVE_WIFI_FAILS=0
    FORCE_OFFLINE=0
    SAW_WIFI_REQUIRED=0
    AUTH_FAILED=0

    while IFS= read -r CAND_FILE; do
        [ -n "$CAND_FILE" ] || continue

        CAND_EMU_FOLDER="$(get_emu_folder "$CAND_FILE")"
        CAND_EMU_NAME="$(get_emu_name "$CAND_EMU_FOLDER")"
        CAND_EMU_PATH="$(get_emu_path "$CAND_EMU_NAME" || true)"
        [ -n "$CAND_EMU_PATH" ] || continue

        rom_matches_static_filters "$CAND_FILE" "$CAND_EMU_FOLDER" "$CAND_EMU_NAME" || continue

        if [ "$FILTER_RA_ONLY" -eq 1 ]; then
            lookup_retroachievements "$CAND_FILE" "$CAND_EMU_NAME" "$FORCE_OFFLINE"
            if [ "$RA_ENABLED" -ne 1 ]; then
                AUTH_FAILED=1
                break
            fi
            if [ "$RA_HAS_ACHIEVEMENTS" -ne 1 ]; then
                if [ "$RA_STATUS" = "wifi_required" ]; then
                    SAW_WIFI_REQUIRED=1
                    CONSECUTIVE_WIFI_FAILS=$((CONSECUTIVE_WIFI_FAILS + 1))
                    if [ "$CONSECUTIVE_WIFI_FAILS" -ge 2 ]; then
                        FORCE_OFFLINE=1
                    fi
                else
                    CONSECUTIVE_WIFI_FAILS=0
                fi
                continue
            fi
        else
            lookup_retroachievements "$CAND_FILE" "$CAND_EMU_NAME"
        fi

        FOUND=1
        PREV_INDEX=""
        FILE="$CAND_FILE"
        EMU_FOLDER="$CAND_EMU_FOLDER"
        EMU_NAME="$CAND_EMU_NAME"
        EMU_PATH="$CAND_EMU_PATH"
        ROM_ALIAS="$(get_rom_alias "$FILE")"
        SYSTEM_NAME="$(get_system_name "$EMU_FOLDER")"
        COVER_ART="$(get_cover_art "$FILE" || true)"
        break
    done <"$SHUFFLE_LIST"

    if [ "$FOUND" -eq 1 ]; then
        return 0
    fi

    RA_DISPLAY="$SAVED_RA_DISPLAY"
    RA_STATUS="$SAVED_RA_STATUS"
    RA_TOTAL="$SAVED_RA_TOTAL"
    RA_HAS_ACHIEVEMENTS="$SAVED_RA_HAS_ACHIEVEMENTS"
    RA_OFFLINE_READY="$SAVED_RA_OFFLINE_READY"
    RA_NEEDS_WIFI="$SAVED_RA_NEEDS_WIFI"
    if [ "$AUTH_FAILED" -eq 1 ]; then
        FILTER_RA_ONLY=0
        RA_DISPLAY=""
        RA_STATUS=""
        RA_TOTAL=0
        RA_HAS_ACHIEVEMENTS=0
        RA_OFFLINE_READY=0
        RA_NEEDS_WIFI=0
        show_message "RetroAchievements login invalid.\nRA filter disabled." 3
    elif [ "$FILTER_RA_ONLY" -eq 1 ] && [ "$SAW_WIFI_REQUIRED" -eq 1 ]; then
        FILTER_RA_ONLY=0
        if [ -n "$FILTER_CONSOLE" ]; then
            show_message "No cached ${FILTER_CONSOLE} games with\nRetroAchievements found.\nConnect to Wi-Fi and try again." 3
        else
            show_message "No cached games with RetroAchievements found.\nConnect to Wi-Fi and try again." 3
        fi
    elif [ "$FILTER_RA_ONLY" -eq 1 ]; then
        FILTER_RA_ONLY=0
        if [ -n "$FILTER_CONSOLE" ]; then
            show_message "No ${FILTER_CONSOLE} games with\nRetroAchievements found." 3
        else
            show_message "No games with RetroAchievements found." 3
        fi
    elif [ -n "$FILTER_CONSOLE" ]; then
        missing_console="$FILTER_CONSOLE"
        FILTER_CONSOLE=""
        show_message "No ${missing_console} games found." 3
    else
        clear_all_filters
        show_message "No games matched your active filters." 3
    fi
    return 2
}

cleanup() {
    rm -f /tmp/stay_awake "$ROM_LIST" "$ALL_ROM_LIST" "$ROM_LIST_TMP" "$CONSOLE_LIST" "$SHUFFLE_LIST" "$MENU_INPUT" "$MENU_OUTPUT"
    stop_presenter
    killall minui-list minui-list-nextui >/dev/null 2>&1 || true
}

main() {
    echo "1" >/tmp/stay_awake
    trap "cleanup" EXIT INT TERM HUP QUIT

    if [ "$PLATFORM" = "tg3040" ] && [ -z "$DEVICE" ]; then
        export DEVICE="brick"
        export PLATFORM="tg5040"
    fi

    allowed_platforms="h700 miyoomini my282 my355 rg35xxplus tg5040 tg5050"
    if ! echo "$allowed_platforms" | grep -q "$PLATFORM"; then
        show_message "$PLATFORM is not a supported platform" 2
        return 1
    fi

    select_presenter
    if ! command -v "$PRESENTER_BIN" >/dev/null 2>&1; then
        show_message "$PRESENTER_BIN not found" 2
        return 1
    fi

    select_list
    HAS_LIST_BIN=0
    if command -v "$LIST_BIN" >/dev/null 2>&1; then
        HAS_LIST_BIN=1
    fi

    init_retroachievements

    if [ -s "$RESUME_GAME_FILE" ]; then
        show_message "Loading previous game..."
    else
        show_message "Finding a random game..."
    fi
    build_rom_list "$SDCARD_PATH/Roms" "$ROM_LIST"

    TOTAL="$(wc -l <"$ROM_LIST" | tr -d '[:space:]')"
    if [ -z "$TOTAL" ] || [ "$TOTAL" -eq 0 ]; then
        show_message "Could not find any games." 2
        return 1
    fi

    cp "$ROM_LIST" "$ALL_ROM_LIST"

    filter_hidden_roms "$ROM_LIST"
    TOTAL="$(wc -l <"$ROM_LIST" | tr -d '[:space:]')"
    if [ -z "$TOTAL" ] || [ "$TOTAL" -eq 0 ]; then
        hidden_count="$(count_hidden_games)"
        if [ "$hidden_count" -gt 0 ]; then
            while true; do
                stop_presenter
                "$PRESENTER_BIN" \
                    --message "All games are hidden." \
                    --message-alignment middle \
                    --inaction-button X --inaction-text "CLEAR LIST" --inaction-show \
                    --cancel-button B --cancel-text "QUIT" --cancel-show \
                    --timeout 0
                all_hidden_rc=$?
                case "$all_hidden_rc" in
                    5)
                        confirm_clear_hidden_games "$hidden_count"
                        confirm_rc=$?
                        case "$confirm_rc" in
                            0)
                                if clear_hidden_games; then
                                    show_cleared_hidden_games_toast "$hidden_count"
                                    break
                                else
                                    show_message "Could not clear hidden games list." 2
                                    return 1
                                fi
                                ;;
                            2)
                                continue
                                ;;
                            *)
                                return 0
                                ;;
                        esac
                        ;;
                    6)
                        # Ignore START button; stay on prompt
                        continue
                        ;;
                    *)
                        return 0
                        ;;
                esac
            done
        else
            show_message "All games are hidden." 3
            return 0
        fi
    fi

    build_console_list "$ROM_LIST" "$CONSOLE_LIST"

    FILE=""
    EMU_FOLDER=""
    EMU_NAME=""
    EMU_PATH=""
    ROM_ALIAS=""
    SYSTEM_NAME=""
    COVER_ART=""
    PREV_INDEX=""
    ROLL_COUNTER=0
    NEED_ROLL=1

    if restore_resume_game; then
        NEED_ROLL=0
    fi

    while true; do
        if [ "$NEED_ROLL" -eq 1 ]; then
            PREV_ACTIVE_FILTERS="$(active_filter_count)"
            roll_random_game
            ROLL_RC=$?
            if [ "$ROLL_RC" -eq 1 ]; then
                return 1
            fi
            if [ "$ROLL_RC" -ne 0 ] && [ -z "$FILE" ]; then
                CUR_ACTIVE_FILTERS="$(active_filter_count)"
                if [ "$TOTAL" -gt 0 ] && [ "$CUR_ACTIVE_FILTERS" -lt "$PREV_ACTIVE_FILTERS" ]; then
                    continue
                fi
                return 1
            fi
            NEED_ROLL=0
        fi

        show_preview "$ROM_ALIAS" "$SYSTEM_NAME" "$COVER_ART" "$RA_DISPLAY"
        EXIT_CODE=$?

        case "$EXIT_CODE" in
            0)
                if [ "$RA_ENABLED" -eq 1 ] && [ "$RA_NEEDS_WIFI" -eq 1 ]; then
                    offline_warning_msg=""
                    if ! is_nextui_wifi_enabled; then
                        offline_warning_msg="Wi-Fi is disabled in NextUI Settings. NextUI will launch in offline mode and won't download achievements for this game. Enable Wi-Fi in NextUI Settings first, or play anyway?"
                    elif ! is_internet_connected; then
                        offline_warning_msg="You are not connected to the internet. You will need to connect during your first launch to download the achievements list, or you won't be able to earn achievements. Play anyway?"
                    fi
                    if [ -n "$offline_warning_msg" ]; then
                        confirm_offline_play "$offline_warning_msg"
                        OFFLINE_RC=$?
                        case "$OFFLINE_RC" in
                            0)
                                break
                                ;;
                            2)
                                save_resume_game "$FILE"
                                return 0
                                ;;
                            *)
                                return 0
                                ;;
                        esac
                    fi
                fi
                break
                ;;
            4)
                NEED_ROLL=1
                ;;
            5)
                if [ "$HAS_LIST_BIN" -eq 1 ]; then
                    show_more_options_menu
                    MENU_EXIT=$?
                    case "$MENU_EXIT" in
                        0)
                            if [ "$TOTAL" -eq 0 ]; then
                                return 0
                            fi
                            NEED_ROLL=1
                            ;;
                        3 | 130 | 143)
                            return 0
                            ;;
                    esac
                fi
                ;;
            2 | 130 | 143)
                return 0
                ;;
            6)
                # Ignore START button; stay on current game
                ;;
            *)
                return 1
                ;;
        esac
    done

    rm -f /tmp/stay_awake "$ROM_LIST" "$ALL_ROM_LIST" "$ROM_LIST_TMP" "$CONSOLE_LIST" "$SHUFFLE_LIST" "$MENU_INPUT" "$MENU_OUTPUT"

    add_game_to_recents "$FILE" "$ROM_ALIAS"
    stop_presenter
    exec "$EMU_PATH" "$FILE"
}

main "$@"
