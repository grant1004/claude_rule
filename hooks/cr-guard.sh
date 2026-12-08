#!/bin/sh
# claude_rule guard: PreToolUse hook for Edit|Write|NotebookEdit.
#
# The main conversation dispatches edits to a worker; it does not make them.
# This hook blocks an edit to a project file when the call comes from the
# main conversation, and lets every call made inside a subagent through.
# A file outside the project directory is not a project file: it is let through.
#
# The script always exits 0. To block a call it prints a PreToolUse "deny"
# decision as JSON on stdout; printing nothing lets the call go ahead. A crash,
# a missing file or a damaged copy of this script therefore prints no decision
# and blocks nothing, so a problem in the guard can never stop work. (Exit
# code 2 would also block, but a shell syntax error exits with 2 as well.)
#
# Set CR_GUARD=off in the environment of a session that is meant to edit files
# itself.

[ "${CR_GUARD:-on}" = "off" ] && exit 0

input=$(cat)

# A tool call made inside a subagent or teammate carries a top-level agent_id.
# Text inside a JSON string has its quotes escaped (\"), so file content that
# merely mentions agent_id cannot match these patterns.
case "$input" in
  *'"agent_id":"'[!\"]*|*'"agent_id": "'[!\"]*) exit 0 ;;
esac

# Plan mode only lets Claude write its own plan file.
case "$input" in
  *'"permission_mode":"plan"'*|*'"permission_mode": "plan"'*) exit 0 ;;
esac

# Pick two keys out of the input, each at its first real occurrence:
#   pair     the file being edited (file_path or notebook_path)
#   cwdpair  the session's working directory (cwd)
pairs=$(printf '%s' "$input" | grep -oE '"(file_path|notebook_path|cwd)"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"')
pair=
cwdpair=
while IFS= read -r line; do
  case "$line" in
    '"cwd"'*) [ -z "$cwdpair" ] && cwdpair=$line ;;
    ?*) [ -z "$pair" ] && pair=$line ;;
  esac
done <<EOF
$pairs
EOF
[ -z "$pair" ] && exit 0

# One pass over three lines: the edited file, cwd, and CLAUDE_PROJECT_DIR.
# Each line is printed twice.
#   First print:  key dropped, JSON escaping of \ and / undone, lower case.
#                 For the edited file this is $path, used by the rules below.
#   Second print: also forward slashes only, no doubled or trailing slash, and
#                 the Git Bash form /d/foo written as d:/foo. These are
#                 $npath, $ncwd and $nenv, used to tell inside from outside.
decoded=$(printf '%s\n%s\n%s\n' "$pair" "$cwdpair" "${CLAUDE_PROJECT_DIR:-}" \
  | sed -E -e '1,2s/^"[a-z_]+"[[:space:]]*:[[:space:]]*"//' -e '1,2s/"$//' -e 's|\\\\|/|g' -e 's|\\/|/|g' \
      -e p \
      -e 's|\\|/|g' -e 's|//+|/|g' -e 's|^/([A-Za-z])/|\1:/|' -e 's|^/([A-Za-z])$|\1:|' -e 's|/$||' \
  | tr 'A-Z' 'a-z')
{
  IFS= read -r path
  IFS= read -r npath
  IFS= read -r unused
  IFS= read -r ncwd
  IFS= read -r unused
  IFS= read -r nenv
} <<EOF
$decoded
EOF
[ -z "$path" ] && exit 0

# The project directory: CLAUDE_PROJECT_DIR when it is set, otherwise cwd.
root=${nenv:-$ncwd}

# A file outside the project directory is let through. A file inside it goes
# on to the rules below, and so does every case that cannot be decided: no
# project directory, a relative path, or a path with a .. segment.
case "$root" in
  /*|[a-z]:|[a-z]:/*)
    case "$npath" in
      */../*|*/..) ;;
      "$root"|"$root"/*) ;;
      /*|[a-z]:/*) exit 0 ;;
    esac ;;
esac

case "$path" in
  */.claude/worktrees/*) ;;      # a worker's worktree is not the main conversation's to edit
  */.claude/*) exit 0 ;;         # Claude Code's own files: plans, memory, settings, rules
esac

case "$path" in
  wip.md|*/wip.md) exit 0 ;;                                  # the task ledger
  claude.md|*/claude.md|claude.local.md|*/claude.local.md) exit 0 ;;
  docs/*.md|*/docs/*.md) exit 0 ;;                            # plans, kickoff notes, analyses
  */info/exclude) exit 0 ;;                                   # git's local exclude file
esac

cat <<'EOF'
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"claude_rule guard: the main conversation must not edit project files itself. Write a dispatch brief and hand this change to the cr-worker agent (use cr-worker-isolated when another worker is using the working directory), update WIP.md, then end the turn. Do not work around this with Bash or PowerShell. The main conversation may write only WIP.md, CLAUDE.md and Markdown files under docs/."}}
EOF
exit 0
