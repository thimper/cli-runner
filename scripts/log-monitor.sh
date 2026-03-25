#!/usr/bin/env bash
# Monitor claude-max-api service logs for errors and auto-fix with Claude Code.
#
# Usage:
#   ./scripts/log-monitor.sh              # run once (check recent errors)
#   ./scripts/log-monitor.sh --follow     # continuously watch for errors
#
# How it works:
#   1. Reads error lines from journalctl for claude-max-api.service
#   2. Deduplicates errors (same message within cooldown window)
#   3. Sends error context to Claude Code for auto-fix
#   4. Server auto-reloads via uvicorn --reload

set -euo pipefail

SERVICE="claude-max-api.service"
PROJECT_DIR="/home/thimper/code/cli-runner"
COOLDOWN=300  # seconds between fixing the same error pattern
LOCK_FILE="/tmp/log-monitor.lock"
STATE_FILE="/tmp/log-monitor-seen.txt"

# Ensure single instance
if [ -f "$LOCK_FILE" ] && kill -0 "$(cat "$LOCK_FILE")" 2>/dev/null; then
    echo "Already running (pid $(cat "$LOCK_FILE"))"
    exit 1
fi
echo $$ > "$LOCK_FILE"
trap 'rm -f "$LOCK_FILE"' EXIT

# Initialize state file for dedup
touch "$STATE_FILE"

# Clean expired entries from state file
clean_state() {
    local now
    now=$(date +%s)
    local tmp
    tmp=$(mktemp)
    while IFS='|' read -r ts hash; do
        if (( now - ts < COOLDOWN )); then
            echo "${ts}|${hash}"
        fi
    done < "$STATE_FILE" > "$tmp"
    mv "$tmp" "$STATE_FILE"
}

# Check if we already processed this error recently
is_seen() {
    local hash="$1"
    clean_state
    grep -q "|${hash}$" "$STATE_FILE" 2>/dev/null
}

mark_seen() {
    local hash="$1"
    echo "$(date +%s)|${hash}" >> "$STATE_FILE"
}

# Extract a fingerprint from an error line (strip timestamps, pids, etc.)
error_fingerprint() {
    echo "$1" | sed -E 's/^[A-Za-z]+ [0-9]+ [0-9:]+//; s/\[.*\]//g; s/[0-9]+//g' | md5sum | cut -d' ' -f1
}

# Send error to Claude Code for auto-fix
auto_fix() {
    local error_context="$1"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [FIXING] Detected error, invoking Claude Code..."
    echo "  Error: $(echo "$error_context" | head -3)"

    claude -p \
        --dangerously-skip-permissions \
        --model sonnet \
        --output-format text \
        -- "You are a service auto-fixer. The cli-runner server at ${PROJECT_DIR} produced these errors in its logs:

\`\`\`
${error_context}
\`\`\`

Investigate the error, find the root cause in the project code under ${PROJECT_DIR}, and fix it.
Rules:
- Only fix the specific error shown, do not refactor or improve unrelated code.
- The server uses uvicorn --reload, so file changes auto-apply.
- If the error is from an external client (bad request), not a code bug, respond with 'NO_FIX_NEEDED' and explain why.
- Be concise." 2>/dev/null

    echo "$(date '+%Y-%m-%d %H:%M:%S') [DONE] Fix attempt complete."
    echo "---"
}

# Process a batch of error lines
process_errors() {
    local error_lines="$1"
    [ -z "$error_lines" ] && return

    local fp
    fp=$(error_fingerprint "$error_lines")

    if is_seen "$fp"; then
        return
    fi

    mark_seen "$fp"
    auto_fix "$error_lines"
}

echo "$(date '+%Y-%m-%d %H:%M:%S') [START] Monitoring ${SERVICE} for errors..."

if [ "${1:-}" = "--follow" ]; then
    # Continuous mode: follow journal
    journalctl --user -u "$SERVICE" -f --no-pager -o short 2>/dev/null | while IFS= read -r line; do
        # Match error patterns: stderr output, ERROR level, tracebacks, HTTP 4xx/5xx
        if echo "$line" | grep -qiE '(error|traceback|exception|HTTP/[0-9.]+" [45][0-9]{2}|\[.*stderr\])'; then
            # Collect context: buffer a few lines
            error_buf="$line"
            for _ in 1 2 3 4 5; do
                if IFS= read -r -t 2 next_line; then
                    error_buf="${error_buf}"$'\n'"${next_line}"
                fi
            done
            process_errors "$error_buf"
        fi
    done
else
    # One-shot: check last 5 minutes
    errors=$(journalctl --user -u "$SERVICE" --since "5 min ago" --no-pager -o short 2>/dev/null \
        | grep -iE '(error|traceback|exception)' \
        | grep -viE '(INFO|200 OK)' || true)

    if [ -n "$errors" ]; then
        process_errors "$errors"
    else
        echo "No errors found in last 5 minutes."
    fi
fi
