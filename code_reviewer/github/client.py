"""GitHub API client — fetches PR diffs, posts reviews, sets check statuses."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

import structlog
from github import Auth, Github, GithubIntegration

from code_reviewer.config import settings
from code_reviewer.schemas import (
    FileDiff,
    Language,
    PRDiff,
    ReviewComment,
    ReviewResult,
)

logger = structlog.get_logger(__name__)

EXTENSION_LANGUAGE_MAP: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".java": Language.JAVA,
    ".cpp": Language.CPP,
    ".cc": Language.CPP,
    ".cxx": Language.CPP,
    ".hpp": Language.CPP,
    ".h": Language.CPP,
    ".c": Language.CPP,
    ".dart": Language.DART,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
}


def _detect_language(filename: str) -> Language:
    ext = PurePosixPath(filename).suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(ext, Language.UNKNOWN)


def _parse_changed_lines(patch: str) -> list[int]:
    """Extract added-line numbers from a unified diff patch."""
    lines: list[int] = []
    current_line = 0
    for raw in patch.splitlines():
        hunk = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk:
            current_line = int(hunk.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            lines.append(current_line)
            current_line += 1
        elif raw.startswith("-"):
            pass  # deleted line — don't advance
        else:
            current_line += 1
    return lines


def _build_line_to_position_map(patch: str) -> dict[int, int]:
    """Build a mapping from absolute file line (right side) to diff position.

    GitHub's `position` parameter is the 1-indexed line within the patch text,
    counting every line including hunk headers, context, additions, and deletions.
    """
    mapping: dict[int, int] = {}
    position = 0
    current_line = 0
    for raw in patch.splitlines():
        position += 1  # position is 1-indexed within the patch
        hunk = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk:
            current_line = int(hunk.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            mapping[current_line] = position
            current_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            pass  # deleted line — don't advance right-side line number
        else:
            # context line — present on both sides
            mapping[current_line] = position
            current_line += 1
    return mapping


class GitHubClient:
    """Wrapper around PyGitHub for PR operations."""

    def __init__(self) -> None:
        if settings.github_private_key and settings.github_app_id:
            auth = Auth.AppAuth(settings.github_app_id, settings.github_private_key)
            gi = GithubIntegration(auth=auth)
            installation = gi.get_installations()[0]
            self._gh = installation.get_github_for_installation()
            logger.info("github_auth", method="app")
        elif settings.github_token:
            self._gh = Github(auth=Auth.Token(settings.github_token))
            logger.info("github_auth", method="token")
        else:
            raise RuntimeError("No GitHub credentials configured (set GITHUB_TOKEN or app keys)")

    async def get_pr_diff(self, repo_full_name: str, pr_number: int) -> PRDiff:
        """Fetch a PR's file-level diffs from the GitHub API."""
        repo = self._gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)
        files_changed = pr.get_files()

        file_diffs: list[FileDiff] = []
        languages: set[Language] = set()

        for f in files_changed:
            lang = _detect_language(f.filename)
            if lang != Language.UNKNOWN:
                languages.add(lang)

            patch = f.patch or ""
            changed_lines = _parse_changed_lines(patch) if patch else []

            file_diffs.append(
                FileDiff(
                    filename=f.filename,
                    status=f.status,
                    language=lang,
                    patch=patch,
                    additions=f.additions,
                    deletions=f.deletions,
                    changed_lines=changed_lines,
                )
            )

        return PRDiff(
            repo_full_name=repo_full_name,
            pr_number=pr_number,
            head_sha=pr.head.sha,
            base_sha=pr.base.sha,
            files=file_diffs,
            languages_detected=languages,
        )

    async def post_review(
        self,
        repo_full_name: str,
        pr_number: int,
        commit_sha: str,
        result: ReviewResult,
    ) -> None:
        """Post a full PR review with inline comments."""
        repo = self._gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)
        commit = repo.get_commit(commit_sha)

        # Check if reviewing own PR - downgrade verdict to avoid API error
        current_user = self._gh.get_user().login
        pr_author = pr.user.login
        is_own_pr = current_user == pr_author

        verdict = "comment" if is_own_pr else result.verdict

        event_map = {
            "approve": "APPROVE",
            "request_changes": "REQUEST_CHANGES",
            "comment": "COMMENT",
        }
        event = event_map.get(verdict, "COMMENT")

        # Build per-file line→position maps from the PR diff
        diff_position_maps: dict[str, dict[int, int]] = {}
        for f in pr.get_files():
            if f.patch:
                diff_position_maps[f.filename] = _build_line_to_position_map(f.patch)

        # Split comments: inline (with valid diff position) vs body-only
        inline_comments = []
        body_comments = []
        for c in result.comments:
            comment_body = f"**{c.severity.upper()}**: {c.title}\n\n{c.body}"
            position = None
            if c.line and c.file_path in diff_position_maps:
                position = diff_position_maps[c.file_path].get(c.line)

            if position:
                inline_comments.append({
                    "path": c.file_path,
                    "position": position,
                    "body": comment_body,
                })
            else:
                # No valid diff position — fold into review body
                line_info = f" (line {c.line})" if c.line else ""
                body_comments.append(
                    f"- **`{c.file_path}`**{line_info}: {comment_body}"
                )

        # Build final review body
        review_body = result.summary
        if body_comments:
            review_body += "\n\n---\n### Additional findings\n\n" + "\n\n".join(body_comments)

        pr.create_review(
            commit=commit,
            body=review_body,
            event=event,
            comments=inline_comments,
        )
        logger.info(
            "review_posted",
            repo=repo_full_name,
            pr=pr_number,
            review_event=event,
            inline_comments=len(inline_comments),
            body_comments=len(body_comments),
        )

    async def set_check_status(
        self,
        repo_full_name: str,
        head_sha: str,
        state: str,
        description: str,
        target_url: str = "",
    ) -> None:
        """Create a commit status (pending / success / failure / error)."""
        repo = self._gh.get_repo(repo_full_name)
        repo.get_commit(head_sha).create_status(
            state=state,
            description=description[:140],
            target_url=target_url,
            context="ai-code-reviewer",
        )
        logger.info("check_status_set", sha=head_sha, state=state)
