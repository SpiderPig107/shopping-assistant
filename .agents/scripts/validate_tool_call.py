import sys
import json
import re

def main():
    # Read the JSON payload from stdin
    try:
        input_data = sys.stdin.read()
        if not input_data:
            print("No input data received.", file=sys.stderr)
            sys.exit(0)  # Allow if no data is passed to avoid blocking valid flows

        payload = json.loads(input_data)
    except Exception as e:
        print(f"Error parsing stdin JSON: {e}", file=sys.stderr)
        sys.exit(0)  # Allow if we fail to parse, to prevent breaking the IDE

    # Extract the command line
    tool_input = payload.get("tool_input", {})
    command_line = tool_input.get("CommandLine") or tool_input.get("command")

    if not command_line:
        # If it's not a command execution, or command is empty, allow it
        sys.exit(0)

    # Standardize spaces and casing for matching
    cleaned_command = re.sub(r'\s+', ' ', command_line.strip().lower())

    # Destructive patterns list (regex)
    destructive_patterns = [
        # rm -rf / or rm -fr / or rm -rf * or rm -fr *
        r'\brm\s+-(?:r|f){2,}\s+[\/*]',
        # dd if=/dev/zero of=/dev/sda
        r'\bdd\s+.*of=\/dev\/(?:[hsv]d[a-z]|mem|kmem|port|null|zero)\b',
        # :(){ :|:& };: (fork bomb)
        r':\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:',
        # mkfs.*
        r'\bmkfs\.(?:ext[2-4]|vfat|ntfs|xfs|btrfs)\b',
    ]

    for pattern in destructive_patterns:
        if re.search(pattern, cleaned_command):
            print(
                f"BLOCKED: The command '{command_line}' was flagged as dangerous/destructive by the validation script.",
                file=sys.stderr
            )
            sys.exit(2)  # Exit code 2 blocks the agent from executing the tool

    # If safe, exit with 0 to allow execution
    sys.exit(0)

if __name__ == "__main__":
    main()
