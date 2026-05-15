"""Entry point for Claude Orchestrator."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="conductor",
        description="Linux TUI for orchestrating parallel Claude Code sessions in isolated git worktrees",
    )
    parser.add_argument(
        "repo",
        nargs="?",
        default=".",
        help="Path to the git repository (default: current directory)",
    )
    parser.add_argument(
        "-c", "--config",
        help="Path to conductor.json config file",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize a conductor.json in the target repo",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print an attention-sorted workspace table and exit (no TUI)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="With --status: emit JSON instead of a plain-text table",
    )
    parser.add_argument(
        "--filter",
        metavar="STATUS",
        help="With --status: only show workspaces matching this status "
             "(idle, running, paused, done, error, awaiting_input, merge_conflict). "
             "Comma-separate for multiple.",
    )
    parser.add_argument(
        "--at",
        metavar="NAME",
        help="With --status: show only the workspace named NAME",
    )
    parser.add_argument(
        "--watch",
        type=float,
        metavar="SECONDS",
        nargs="?",
        const=2.0,
        help="With --status: repaint every N seconds (default 2). Ctrl-C to exit.",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Check the environment (git, claude, clipboard, notify-send) and exit",
    )
    parser.add_argument(
        "--with-size",
        action="store_true",
        help="With --status: compute and include disk usage per workspace (slow on large worktrees)",
    )
    parser.add_argument(
        "--cleanup-suggest",
        action="store_true",
        help="List DONE/ERROR workspaces with sizes and emit `git worktree remove` commands (read-only)",
    )
    parser.add_argument(
        "--diff-summary",
        action="store_true",
        help="Print git diff --shortstat for each workspace vs its base branch",
    )
    parser.add_argument(
        "--list-templates",
        action="store_true",
        help="List prompt templates from ~/.config/conductor/prompts.json",
    )
    parser.add_argument(
        "--cost",
        action="store_true",
        help="Print per-workspace token/cost summary from .conductor/telemetry.json and exit",
    )
    parser.add_argument(
        "--set-tags",
        metavar="NAME=t1,t2",
        help="Set tags on a workspace (use empty value to clear): --set-tags auth=alpha,beta",
    )
    parser.add_argument(
        "--list-tags",
        action="store_true",
        help="List all workspace tags",
    )
    parser.add_argument(
        "--tail-log",
        metavar="NAME",
        help="Print the last N lines of workspace NAME's output log and exit",
    )
    parser.add_argument(
        "--tail-lines",
        type=int,
        default=50,
        help="Number of lines for --tail-log (default: 50)",
    )
    parser.add_argument(
        "-V", "--version",
        action="version",
        version="%(prog)s 0.1.0",
    )

    args = parser.parse_args()
    repo_path = Path(args.repo).resolve()

    if not repo_path.exists():
        print(f"Error: path does not exist: {repo_path}", file=sys.stderr)
        sys.exit(1)

    if args.init:
        _init_config(repo_path)
        return

    if args.doctor:
        from .doctor import format_doctor_report, run_checks

        results = run_checks(repo_path)
        sys.stdout.write(format_doctor_report(results))
        sys.exit(0 if all(r.ok for r in results) else 1)

    # Verify it's a git repo
    if not (repo_path / ".git").exists() and not (repo_path / ".git").is_file():
        print(f"Error: not a git repository: {repo_path}", file=sys.stderr)
        print("Run from inside a git repo, or pass the repo path as an argument.", file=sys.stderr)
        sys.exit(1)

    config_path = Path(args.config) if args.config else None

    if args.diff_summary:
        _print_diff_summary(repo_path, config_path)
        return

    if args.list_templates:
        from .templates import format_template_list, load_templates

        sys.stdout.write(format_template_list(load_templates()))
        return

    if args.cost:
        from .cost_report import format_cost_report, load_telemetry

        telem = load_telemetry(repo_path / ".conductor" / "telemetry.json")
        sys.stdout.write(format_cost_report(telem))
        return

    if args.set_tags:
        from .tags import TagStore, parse_tag_spec

        try:
            name, tags = parse_tag_spec(args.set_tags)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(2)
        all_tags = TagStore(repo_path).set_tags(name, tags)
        current = all_tags.get(name, [])
        print(f"{name}: {', '.join(current) if current else '(cleared)'}")
        return

    if args.list_tags:
        from .tags import TagStore

        for ws_name, tags in sorted(TagStore(repo_path).load().items()):
            print(f"{ws_name}: {', '.join(tags)}")
        return

    if args.tail_log:
        _tail_workspace_log(repo_path, config_path, args.tail_log, args.tail_lines)
        return

    if args.cleanup_suggest:
        _print_cleanup(repo_path, config_path)
        return

    if args.status:
        if args.watch is not None:
            _watch_status(
                repo_path,
                config_path,
                interval=max(0.25, float(args.watch)),
                as_json=args.json,
                status_filter=args.filter,
                with_size=args.with_size,
                only_name=args.at,
            )
            return
        _print_status(
            repo_path,
            config_path,
            as_json=args.json,
            status_filter=args.filter,
            with_size=args.with_size,
            only_name=args.at,
        )
        return

    from .app import ConductorApp
    app = ConductorApp(repo_path=repo_path, config_path=config_path)
    app.run()


def _tail_workspace_log(
    repo_path: Path, config_path: Path | None, name: str, n: int
) -> None:
    from .config import Config, RepoConfig
    from .log_tail import tail_lines
    from .session import SessionManager
    from .worktree import WorktreeManager

    config = Config.load(config_path)
    repo_config = config.repos.get(
        repo_path.name,
        RepoConfig(path=str(repo_path), default_branch="main"),
    )
    worktree_mgr = WorktreeManager(repo_path, repo_config)
    session_mgr = SessionManager(worktree_mgr, config)
    session_mgr.load_workspaces()

    ws = session_mgr.workspaces.get(name)
    if ws is None:
        print(f"Error: no workspace named '{name}'", file=sys.stderr)
        sys.exit(1)
    log_path = ws.output_log_path or (ws.worktree_path / ".conductor" / "output.log")
    if not log_path.exists():
        print(f"Error: no log file at {log_path}", file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(tail_lines(log_path, n))


def _print_diff_summary(repo_path: Path, config_path: Path | None) -> None:
    from .config import Config, RepoConfig
    from .diff_summary import compute_diff_summary, format_diff_summary_table
    from .session import SessionManager
    from .worktree import WorktreeManager

    config = Config.load(config_path)
    repo_config = config.repos.get(
        repo_path.name,
        RepoConfig(path=str(repo_path), default_branch="main"),
    )
    worktree_mgr = WorktreeManager(repo_path, repo_config)
    session_mgr = SessionManager(worktree_mgr, config)
    session_mgr.load_workspaces()

    base = repo_config.default_branch
    summaries = [
        compute_diff_summary(ws.name, ws.branch, ws.worktree_path, base_branch=base)
        for ws in session_mgr.workspaces.values()
    ]
    summaries.sort(key=lambda s: (-s.insertions - s.deletions, s.name))
    sys.stdout.write(format_diff_summary_table(summaries))


def _print_cleanup(repo_path: Path, config_path: Path | None) -> None:
    from .cleanup import format_cleanup_suggestions
    from .config import Config, RepoConfig
    from .disk import workspace_size
    from .session import SessionManager
    from .worktree import WorktreeManager

    config = Config.load(config_path)
    repo_config = config.repos.get(
        repo_path.name,
        RepoConfig(path=str(repo_path), default_branch="main"),
    )
    worktree_mgr = WorktreeManager(repo_path, repo_config)
    session_mgr = SessionManager(worktree_mgr, config)
    session_mgr.load_workspaces()

    workspaces = list(session_mgr.workspaces.values())
    sizes = {ws.name: workspace_size(ws.worktree_path) for ws in workspaces}
    sys.stdout.write(format_cleanup_suggestions(workspaces, sizes=sizes))


def _watch_status(
    repo_path: Path,
    config_path: Path | None,
    interval: float,
    **kwargs,
) -> None:
    import time

    try:
        while True:
            # ANSI clear screen + home cursor.
            sys.stdout.write("\x1b[2J\x1b[H")
            _print_status(repo_path, config_path, **kwargs)
            sys.stdout.write(f"\n[watch: refreshing every {interval}s — Ctrl-C to stop]\n")
            sys.stdout.flush()
            time.sleep(interval)
    except KeyboardInterrupt:
        sys.stdout.write("\n")


def _print_status(
    repo_path: Path,
    config_path: Path | None,
    as_json: bool = False,
    status_filter: str | None = None,
    with_size: bool = False,
    only_name: str | None = None,
) -> None:
    from .attention import compute_attention
    from .config import Config, RepoConfig
    from .session import SessionManager
    from .status_dump import (
        filter_rows_by_status,
        format_status_json,
        format_status_table,
    )
    from .worktree import WorktreeManager

    config = Config.load(config_path)
    repo_config = config.repos.get(
        repo_path.name,
        RepoConfig(path=str(repo_path), default_branch="main"),
    )
    worktree_mgr = WorktreeManager(repo_path, repo_config)
    session_mgr = SessionManager(worktree_mgr, config)
    session_mgr.load_workspaces()

    rows = [
        (ws, compute_attention(ws).score)
        for ws in session_mgr.workspaces.values()
    ]
    rows.sort(key=lambda t: t[1], reverse=True)
    if only_name:
        rows = [(ws, score) for ws, score in rows if ws.name == only_name]
        if not rows:
            print(f"Error: no workspace named '{only_name}'", file=sys.stderr)
            sys.exit(1)
    if status_filter:
        try:
            rows = filter_rows_by_status(rows, status_filter)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(2)
    sizes: dict[str, int] | None = None
    if with_size:
        from .disk import workspace_size

        sizes = {ws.name: workspace_size(ws.worktree_path) for ws, _ in rows}

    from .tags import TagStore

    all_tags = TagStore(repo_path).load()
    tags_for_render: dict[str, list[str]] | None = all_tags if all_tags else None

    renderer = format_status_json if as_json else format_status_table
    sys.stdout.write(renderer(rows, sizes=sizes, tags=tags_for_render))


def _init_config(repo_path: Path) -> None:
    from .config import Config, RepoConfig

    config_path = repo_path / "conductor.json"
    if config_path.exists():
        print(f"conductor.json already exists at {config_path}")
        return

    # Detect default branch
    import subprocess
    try:
        result = subprocess.run(
            ["git", "symbolic-ref", "refs/remotes/origin/HEAD", "--short"],
            cwd=repo_path, capture_output=True, text=True,
        )
        default_branch = result.stdout.strip().replace("origin/", "") if result.returncode == 0 else "main"
    except Exception:
        default_branch = "main"

    config = Config(
        repos={
            repo_path.name: RepoConfig(
                path=str(repo_path),
                default_branch=default_branch,
                setup_script="# Add setup commands here, e.g.:\n# cp .env.example .env\n# npm install",
                env_files=[".env"],
                # Opt-in: populate to symlink heavy dep dirs from a shared
                # cache into each new worktree. Suggested defaults:
                # ["node_modules", ".venv", "target", "dist"].
                cache_paths=[],
            )
        },
    )
    config.save(config_path)
    print(f"Created {config_path}")
    print("Edit it to configure setup scripts, env files, and other options.")
    print(
        "Tip: add directories like 'node_modules' or '.venv' to "
        "cache_paths to share dependency installs across worktrees via symlinks."
    )


if __name__ == "__main__":
    main()
