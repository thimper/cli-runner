#!/usr/bin/env python3
"""Demo: use cli_runner to call Claude Code CLI and stream events."""

import sys
from cli_runner import CLIRunner, CLIConfig, ClaudeAdapter, EventType


def on_event(event_type, event):
    if event_type == EventType.INIT:
        print(f"\n[session] {event.session_id}\n")

    elif event_type == EventType.TEXT:
        print(event.text, end="", flush=True)

    elif event_type == EventType.TOOL_USE:
        print(f"\n  >> tool: {event.tool_name}  path: {event.path}")

    elif event_type == EventType.TOOL_RESULT:
        pass  # tool output, usually large

    elif event_type == EventType.ERROR:
        print(f"\n[error] {event.message}", file=sys.stderr)

    elif event_type == EventType.RESULT:
        if event.text:
            print(f"\n[result] {event.text[:200]}")

    elif event_type == EventType.DONE:
        print(f"\n\n--- done (exit={event.exit_code}, "
              f"cancelled={event.cancelled}, timed_out={event.timed_out}) ---")


def main():
    prompt = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "Hello! Say hi in one sentence."

    runner = CLIRunner(ClaudeAdapter(), callback=on_event)
    config = CLIConfig(
        prompt=prompt,
        model="sonnet",
        startup_timeout=60,
        stale_timeout=120,
    )

    print(f"Prompt: {prompt}")
    print("Streaming...\n")
    done = runner.run(config)

    if done.stderr_lines:
        print("\nStderr:", file=sys.stderr)
        for line in done.stderr_lines[:5]:
            print(f"  {line}", file=sys.stderr)


if __name__ == "__main__":
    main()
