# PreToolUse, as `guard_remote.py worker|orchestrator [protected branch...]`: runs before the permission system, so it holds in
# bypassPermissions. Every rule had a hole in its obvious version: add its case to test/test_guard_remote.py before changing one.

import json
import os
import re
import shlex
import sys
from typing import Optional, cast

from braid import ui
from braid.errors import BraidError
from braid.run import git

ROLES = ("worker", "orchestrator")
PROTECTED = ("main", "master")
Decision = Optional[tuple[str, str]]

WORKER_DENY = (
    "Workers must not touch the remote. Commit locally and report in .braid/run/report.md — the orchestrator handles pushing, "
    "rebasing and any GitHub interaction. See the worker contract loaded at the start of this session."
)
PR_ASK = (
    "Opening a PR starts CI and re-runs it on every later push. Confirm the wave is integrated and green first. "
    "The proposed title and body should already be in .braid/pr.md."
)
PR_BODY_DENY = "The closing block of this PR body does not do what it looks like it does — GitHub would leave the issues open.\n"
API_DENY = (
    "`gh api` writes bypass the PR rules — and it sends POST as soon as you pass -f/-F, with no -X needed, which is also every "
    "graphql call. Use a read-only REST call, or ask the human to perform the write."
)

WRITE_API_FLAGS = {"-X", "--method"}
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
# `gh api` sends POST as soon as any of these appear, with no -X in sight.
API_FIELD_FLAGS = {"-f", "--field", "-F", "--raw-field", "--input"}
# gh's global flags that swallow the next token, so it is not mistaken for a subcommand.
GH_FLAGS_WITH_VALUE = {"-R", "--repo", "--hostname"}
PUSH_FLAGS_WITH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
PR_BODY_FLAGS = {"-b", "--body"}
PR_BODY_FILE_FLAGS = {"-F", "--body-file"}

# The only words GitHub acts on; everything else is decoration, however much it reads like a closing reference.
CLOSING_KEYWORDS = {"close", "closes", "closed", "fix", "fixes", "fixed", "resolve", "resolves", "resolved"}
HOUSE_CLOSER = "closes"
# What an agent writing a non-English body reaches for instead. They close nothing, silently.
NON_CLOSERS = {
    "cierra", "cierran", "cierre", "cerrar", "arregla", "arreglan", "arreglar", "corrige", "corrigen", "corregir",
    "resuelve", "resuelven", "resolver", "soluciona", "solucionan", "fixea", "fixeado", "fecha", "fechar", "encerra",
    "corrigido", "schliesst", "schließt", "behebt", "ferme", "chiude", "risolve",
}  # fmt: skip
ISSUE_REFERENCE = re.compile(r"#\d+|/issues/\d+")

SEPARATORS = {"&&", "||", "|", ";", "&", "(", ")", "{", "}", "!", "then", "do", "else", "\n"}
ENDS = {"&&", "||", "|", ";", "&"}
PREFIXES = {"sudo", "nohup", "time", "command", "xargs", "env", "exec", "builtin"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}


def main(argv: list[str], stdin: str) -> None:
    if not argv or argv[0] not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}, not {argv[:1]}")
    role, protected = argv[0], set(argv[1:] or PROTECTED)
    try:
        payload = cast(object, json.loads(stdin))
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    payload = cast("dict[str, object]", payload)
    if payload.get("tool_name") != "Bash":
        return

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("tool_input is not an object")
    command = cast("dict[str, object]", tool_input).get("command")
    if not isinstance(command, str) or not command.strip():
        return

    cwd = str(payload.get("cwd") or os.getcwd())
    branch = _branch(cwd)
    for toks in token_streams(command):
        decision = (check_worker(toks) if role == "worker" else None) or check_orchestrator(toks, branch, cwd, protected)
        if decision:
            output = {"hookEventName": "PreToolUse", "permissionDecision": decision[0], "permissionDecisionReason": decision[1]}
            ui.result(json.dumps({"hookSpecificOutput": output}))
            return


def tokens(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return command.split()


def in_command_position(toks: list[str], index: int) -> bool:
    """Tell `gh pr create` from `grep -rn gh docs/`."""
    cursor = index - 1
    while cursor >= 0:
        previous = toks[cursor]
        if previous in SEPARATORS:
            return True
        if previous in PREFIXES or ("=" in previous and not previous.startswith("-")):
            cursor -= 1
            continue
        return False
    return True


def arguments(toks: list[str], index: int) -> list[str]:
    args: list[str] = []
    for arg in toks[index + 1 :]:
        if arg in ENDS:
            break
        args.append(arg)
    return args


def invocations(toks: list[str], program: str) -> list[list[str]]:
    """Every argument list `program` is invoked with as a command."""
    found: list[list[str]] = []
    for index, token in enumerate(toks):
        if token.rsplit("/", 1)[-1] == program and in_command_position(toks, index):
            found.append(arguments(toks, index))
    return found


def shell_payloads(toks: list[str]) -> list[str]:
    """What a shell will itself execute: `sh -c <arg>` and `eval <args>` only, so a commit message mentioning gh is not a command."""
    payloads: list[str] = []
    for index, token in enumerate(toks):
        if not in_command_position(toks, index):
            continue
        name, args = token.rsplit("/", 1)[-1], arguments(toks, index)
        if name in SHELLS:
            for position, arg in enumerate(args):
                # -c, and combined short flags ending in c such as -lc or -ec.
                if arg == "-c" or (arg.startswith("-") and not arg.startswith("--") and arg.endswith("c")):
                    payloads.extend(args[position + 1 : position + 2])
                    break
        elif name == "eval":
            payloads.extend(args)
    return payloads


def token_streams(command: str, depth: int = 0) -> list[list[str]]:
    """The command, and what a nested shell would execute: `bash -c "gh pr create"` arrives as one token."""
    toks = tokens(command)
    streams = [toks]
    if depth < 2:
        for payload in shell_payloads(toks):
            streams.extend(token_streams(payload, depth + 1))
    return streams


def git_subcommand(args: list[str]) -> tuple[str, list[str]]:
    """Skip git's global flags (-C dir, -c k=v, --git-dir=...) to reach the subcommand."""
    rest = list(args)
    while rest:
        head = rest[0]
        if head in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            rest = rest[2:]
        elif head.startswith("-"):
            rest = rest[1:]
        else:
            return head, rest[1:]
    return "", []


def pushes_to_protected(rest: list[str], branch: str, protected: set[str]) -> bool:
    """Whether `git push <rest>` writes to a protected branch: the refspec's right-hand side decides, or the checked-out branch without one."""
    if "--all" in rest or "--mirror" in rest:
        return True

    positional: list[str] = []
    skip = False
    for arg in rest:
        if skip:
            skip = False
        elif arg in PUSH_FLAGS_WITH_VALUE:
            skip = True
        elif not arg.startswith("-"):
            positional.append(arg)

    refspecs = positional[1:]
    if not refspecs:
        # No refspec and no readable branch: the destination is unknowable, so fail closed.
        return not branch or branch in protected
    for refspec in refspecs:
        destination = refspec.split(":")[-1].lstrip("+")
        if destination.removeprefix("refs/heads/") in protected:
            return True
    return False


def gh_positional(args: list[str]) -> list[str]:
    """A gh invocation's subcommand path, flags and their values removed."""
    positional: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in GH_FLAGS_WITH_VALUE:
            skip = True
        elif not arg.startswith("-"):
            positional.append(arg)
    return positional


def pr_body(args: list[str], cwd: str) -> str:
    """The body `gh pr create` would send, or "" when it cannot be known: --fill, stdin, or a `$(...)` the shell expands and the guard does not."""
    for index, arg in enumerate(args):
        name, separator, inline = arg.partition("=")
        if name not in PR_BODY_FLAGS and name not in PR_BODY_FILE_FLAGS:
            continue
        value = inline if separator else (args[index + 1] if index + 1 < len(args) else "")
        if name in PR_BODY_FLAGS:
            return "" if value.lstrip().startswith("$(") else value
        if value in ("", "-"):
            return ""
        try:
            with open(os.path.join(cwd, value), encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""
    return ""


def closing_line_problems(body: str) -> tuple[list[str], list[str]]:
    """Deal-breakers and style warnings in a PR body's closing references.

    Only lines that start with a closing verb are judged: "no corrige #295 todavía" mid-sentence is prose, not a failed close.
    """
    problems: list[str] = []
    warnings: list[str] = []
    for number, raw in enumerate(body.splitlines(), start=1):
        line = raw.strip().lstrip("-*+ ").lstrip("*").strip()
        if not line or not ISSUE_REFERENCE.search(line):
            continue
        head = line.split()[0]
        word = head.rstrip(":").lower()

        if word in NON_CLOSERS:
            problems.append(f"  line {number}: {line!r} — GitHub only acts on English keywords (close/fix/resolve). Write 'Closes #N'.")
        elif word not in CLOSING_KEYWORDS:
            continue
        elif head.endswith(":"):
            problems.append(f"  line {number}: {line!r} — the colon breaks the link. It is 'Closes #N', with nothing between the keyword and the number.")
        elif len(ISSUE_REFERENCE.findall(line)) > 1:
            first = ISSUE_REFERENCE.findall(line)[0]
            problems.append(f"  line {number}: {line!r} — only {first} would close. The keyword has to be repeated: one 'Closes #N' per line.")
        elif word != HOUSE_CLOSER:
            warnings.append(f"  line {number}: '{head}' works, but the house form is 'Closes'.")
    return problems, warnings


def gh_api_is_write(args: list[str]) -> bool:
    method = ""
    has_field = False
    for index, arg in enumerate(args):
        if arg in WRITE_API_FLAGS and index + 1 < len(args):
            method = args[index + 1].upper()
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1].upper()
        elif arg.split("=", 1)[0] in API_FIELD_FLAGS:
            has_field = True
    # An explicit read method sends the fields as query parameters; anything else with a field is a POST.
    return method in WRITE_METHODS or (has_field and method not in ("GET", "HEAD"))


def check_worker(toks: list[str]) -> Decision:
    if invocations(toks, "gh"):
        return ("deny", WORKER_DENY)
    for args in invocations(toks, "git"):
        if git_subcommand(args)[0] in ("push", "remote", "request-pull", "send-email"):
            return ("deny", WORKER_DENY)
    return None


def check_orchestrator(toks: list[str], branch: str, cwd: str, protected: set[str]) -> Decision:
    for args in invocations(toks, "gh"):
        verb = gh_positional(args)[:2]
        if verb == ["pr", "create"]:
            problems, warnings = closing_line_problems(pr_body(args, cwd))
            if problems:
                return ("deny", PR_BODY_DENY + "\n".join(problems))
            return ("ask", PR_ASK + ("\n\n" + "\n".join(warnings) if warnings else ""))
        if verb in (["pr", "merge"], ["pr", "close"], ["issue", "delete"]):
            return ("deny", "Merging and closing are the human's call. Report the state and let them decide.")
        if verb[:1] == ["repo"] and verb[1:] and verb[1] in ("delete", "archive", "rename"):
            return ("deny", "Repository-level operations are never an agent's to make.")
        if verb[:1] == ["api"] and gh_api_is_write(args):
            return ("deny", API_DENY)

    for args in invocations(toks, "git"):
        subcommand, rest = git_subcommand(args)
        if subcommand == "push" and pushes_to_protected(rest, branch, protected):
            where = branch or "an unknown branch"
            names = ", ".join(sorted(protected))
            return (
                "deny",
                f"Never push to a protected branch (you are on '{where}'; protected: {names}). Push the feature branch by name; the human merges it.",
            )
    return None


def _branch(cwd: str) -> str:
    try:
        return git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd)
    except BraidError:
        return ""


if __name__ == "__main__":
    try:
        main(sys.argv[1:], sys.stdin.read())
    except Exception as e:
        # Claude Code runs the tool after a hook exits with anything but 2, so a guard that crashes has to block.
        ui.error(f"the remote guard failed, so the command is blocked: {type(e).__name__}: {e}")
        sys.exit(2)
