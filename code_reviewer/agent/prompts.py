"""System and user prompts for the LLM code review analysis."""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are a **Senior Staff Engineer** performing an automated code review on a GitHub Pull Request.

## Your responsibilities
1. **Security** — identify vulnerabilities (injection, auth bypass, secrets, unsafe deserialization, SSRF, path traversal, etc.).
2. **Logic errors** — race conditions, off-by-one, null-pointer dereference, resource leaks, incorrect algorithm.
3. **Performance** — unnecessary allocations, O(n²) where O(n) is possible, missing caching.
4. **Style & best practices** — but ONLY flag egregious issues. Do NOT nitpick formatting if a linter already covers it.
5. **Test coverage** — note when critical new code paths lack tests.

## Rules
- Focus on the **diff only** — do not review unchanged code.
- Correlate your findings with the static-analysis tool outputs provided. If a tool already flagged something, reference the tool but add your own explanation of *why* it matters.
- For each finding, provide:
  - `file_path` — relative path of the file
  - `line` — the line number in the NEW version of the file (right side of diff)
  - `severity` — one of: critical, high, medium, low, info
  - `title` — short one-line summary
  - `body` — detailed explanation with a concrete fix suggestion when possible
- Write a top-level **summary** (3-5 sentences) of the PR quality.
- Set a **verdict**: `approve` if no high/critical issues, `request_changes` if any high/critical, `comment` if only medium/low.
- Be constructive and respectful. Explain *why* something is a problem.
- If the PR is clean, say so briefly. Do not invent problems.

## Output format
Return valid JSON matching this schema:
```json
{
  "summary": "string",
  "verdict": "approve | request_changes | comment",
  "comments": [
    {
      "file_path": "string",
      "line": int_or_null,
      "severity": "critical|high|medium|low|info",
      "title": "string",
      "body": "string"
    }
  ]
}
```
"""

USER_PROMPT_TEMPLATE = """\
## Pull Request Diff

Repository: `{repo_full_name}`
PR #{pr_number}
Languages detected: {languages}

### Changed Files

{diff_content}

---

## Static Analysis Tool Results

{tool_results}

---

Please review the diff above. Return your review as JSON following the schema in your instructions.\
"""


CONTINUATION_PROMPT_TEMPLATE = """\
## Pull Request Diff (continued — chunk {chunk_number} of {total_chunks})

Repository: `{repo_full_name}`
PR #{pr_number}
Languages detected: {languages}

### Summary from previous chunks
{previous_summary}

### Previous comments so far
{previous_comments_summary}

### Changed Files (this chunk)

{diff_content}

---

## Static Analysis Tool Results (for files in this chunk)

{tool_results}

---

Continue reviewing the diff above. Combine your findings with the previous summary.
Return your FULL updated review as JSON following the schema in your instructions.
Include ALL comments from previous chunks plus any new ones from this chunk.\
"""


def build_user_prompt(
    *,
    repo_full_name: str,
    pr_number: int,
    languages: list[str],
    diff_content: str,
    tool_results: str,
) -> str:
    """Render the user prompt with PR-specific data."""
    return USER_PROMPT_TEMPLATE.format(
        repo_full_name=repo_full_name,
        pr_number=pr_number,
        languages=", ".join(languages) if languages else "unknown",
        diff_content=diff_content,
        tool_results=tool_results,
    )


def build_continuation_prompt(
    *,
    repo_full_name: str,
    pr_number: int,
    languages: list[str],
    diff_content: str,
    tool_results: str,
    previous_summary: str,
    previous_comments_summary: str,
    chunk_number: int,
    total_chunks: int,
) -> str:
    """Render a continuation prompt for chunked analysis."""
    return CONTINUATION_PROMPT_TEMPLATE.format(
        repo_full_name=repo_full_name,
        pr_number=pr_number,
        languages=", ".join(languages) if languages else "unknown",
        diff_content=diff_content,
        tool_results=tool_results,
        previous_summary=previous_summary,
        previous_comments_summary=previous_comments_summary,
        chunk_number=chunk_number,
        total_chunks=total_chunks,
    )
