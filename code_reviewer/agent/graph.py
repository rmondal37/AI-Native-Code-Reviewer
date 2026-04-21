"""LangGraph agent — orchestrates the multi-step review pipeline.

Graph structure:
  plan_tools → run_tools → analyse_with_llm → finalise

The agent decides which tools to invoke based on detected languages,
runs them (possibly in parallel), collects results, feeds everything
to the configured LLM provider, and produces a structured ReviewResult.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, TypedDict

import structlog
from langgraph.graph import END, StateGraph

from code_reviewer.agent.prompts import SYSTEM_PROMPT, build_user_prompt, build_continuation_prompt
from code_reviewer.config import settings
from code_reviewer.schemas import (
    Language,
    PRDiff,
    ReviewComment,
    ReviewResult,
    ToolResult,
)
from code_reviewer.tools.registry import get_tools_for_languages

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# State schema for the graph
# ---------------------------------------------------------------------------

class ReviewState(TypedDict, total=False):
    pr_diff: PRDiff
    selected_tools: list[str]
    tool_results: list[ToolResult]
    llm_response: dict[str, Any]
    review_result: ReviewResult
    error: str


# ---------------------------------------------------------------------------
# Node implementations
# ---------------------------------------------------------------------------

async def plan_tools(state: ReviewState) -> ReviewState:
    """Decide which tools to run based on languages in the diff."""
    pr_diff = state["pr_diff"]
    languages = pr_diff.languages_detected

    if not languages:
        # Fallback: always run semgrep at minimum
        languages = {Language.PYTHON}

    tools = get_tools_for_languages(languages)
    tool_names = [t.name for t in tools]

    # Short-circuit: if the PR is tiny (≤3 files, ≤50 lines), skip heavy tools
    total_additions = sum(f.additions for f in pr_diff.files)
    if len(pr_diff.files) <= 3 and total_additions <= 50:
        # Keep only fast tools (semgrep, ruff) for small PRs
        fast_tools = {"semgrep", "ruff", "bandit", "cppcheck", "dart_analyze"}
        tool_names = [t for t in tool_names if t in fast_tools]

    logger.info("tools_planned", tools=tool_names, languages=list(languages))
    return {**state, "selected_tools": tool_names}


async def run_tools(state: ReviewState) -> ReviewState:
    """Execute selected analysis tools concurrently."""
    pr_diff = state["pr_diff"]
    selected_names = set(state.get("selected_tools", []))

    # Build a temporary directory path for the repo checkout
    # In production, the worker would have already cloned the repo
    # For now, we use a placeholder that would be set by the task
    repo_dir = state.get("repo_dir", "/tmp/repo")  # type: ignore[arg-type]

    changed_files = [f.filename for f in pr_diff.files if f.status != "removed"]

    from code_reviewer.tools.registry import TOOL_REGISTRY

    tools_to_run = [t for t in TOOL_REGISTRY if t.name in selected_names]

    # Run tools concurrently
    async def _run_one(tool):  # type: ignore[no-untyped-def]
        try:
            return await tool.run(repo_dir, changed_files)
        except Exception as exc:
            logger.error("tool_failed", tool=tool.name, error=str(exc))
            return ToolResult(
                tool_name=tool.name,
                success=False,
                error=str(exc),
            )

    results = await asyncio.gather(*[_run_one(t) for t in tools_to_run])

    logger.info(
        "tools_completed",
        total=len(results),
        findings=sum(len(r.findings) for r in results),
    )
    return {**state, "tool_results": list(results)}


def _parse_llm_json(raw_text: str) -> dict:
    """Extract and parse JSON from an LLM response, handling markdown fences and preamble."""

    # Try markdown code fences first
    json_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', raw_text, re.DOTALL)
    if json_match:
        raw_text = json_match.group(1).strip()
    else:
        raw_text = raw_text.strip()
        # Remove common preamble text before JSON
        for prefix in ('Here', 'Based on', 'After reviewing'):
            if raw_text.startswith(prefix):
                start_brace = raw_text.find('{')
                start_bracket = raw_text.find('[')
                candidates = [x for x in [start_brace, start_bracket] if x != -1]
                if candidates:
                    raw_text = raw_text[min(candidates):]
                break

    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        logger.error("llm_json_parse_failed", raw=raw_text[:500])
        return {
            "summary": "Failed to parse LLM response.",
            "verdict": "comment",
            "comments": [],
        }


# Spurious tool finding filters — applied before LLM sees them
_SPURIOUS_RULES = {"E902", "fatal"}
_SPURIOUS_MESSAGES = {"No such file or directory", "No module named"}


def _normalize_tool_path(path: str) -> str:
    """Strip /workspace/ prefix from Docker sandbox paths."""
    if path.startswith("/workspace/"):
        return path[len("/workspace/"):]
    return path


def _is_spurious_finding(finding) -> bool:
    """Check if a tool finding is spurious (file-not-found, import error, etc.)."""
    if finding.rule_id in _SPURIOUS_RULES:
        return True
    if any(msg in finding.message for msg in _SPURIOUS_MESSAGES):
        return True
    return False


def _format_diff_for_files(files: list, tool_results: list[ToolResult]) -> tuple[str, str]:
    """Format diff content and tool results for a set of files.

    Returns (diff_content, tool_results_text).
    """
    filenames = {f.filename for f in files}

    # Format diffs
    diff_parts = []
    for f in files:
        diff_parts.append(
            f"### `{f.filename}` ({f.status}, {f.language.value})\n```diff\n{f.patch}\n```"
        )
    diff_content = "\n\n".join(diff_parts)

    # Format tool results — only non-spurious findings for files in this chunk
    tool_parts = []
    for tr in tool_results:
        chunk_findings = [
            finding for finding in tr.findings
            if not _is_spurious_finding(finding)
            and (_normalize_tool_path(finding.file_path) in filenames)
        ]
        if chunk_findings:
            findings_text = "\n".join(
                f"  - [{f.severity}] {_normalize_tool_path(f.file_path)}:{f.line or '?'} — {f.title}: {f.message}"
                for f in chunk_findings
            )
            tool_parts.append(f"**{tr.tool_name}** ({len(chunk_findings)} findings):\n{findings_text}")
    tool_results_text = "\n\n".join(tool_parts) if tool_parts else "No tool findings for these files."

    return diff_content, tool_results_text


def _summarise_comments(comments: list[dict]) -> str:
    """Build a short text summary of existing comments for continuation prompts."""
    if not comments:
        return "No comments yet."
    lines = []
    for c in comments:
        lines.append(
            f"- [{c.get('severity', '?')}] `{c.get('file_path', '?')}` line {c.get('line', '?')}: {c.get('title', '')}"
        )
    return "\n".join(lines)


async def analyse_with_llm(state: ReviewState) -> ReviewState:
    """Send the diff + tool results to the configured LLM provider for semantic analysis.

    For large PRs, splits files into chunks and calls the LLM per chunk with a
    rolling summary so each call stays within context limits and produces
    higher-quality output.
    """
    from code_reviewer.llm import get_llm_provider

    pr_diff = state["pr_diff"]
    tool_results = state.get("tool_results", [])
    provider = get_llm_provider()

    chunk_size = settings.llm_chunk_size
    files = pr_diff.files
    languages = [lang.value for lang in pr_diff.languages_detected]

    # Decide whether to chunk
    if chunk_size <= 0 or len(files) <= chunk_size:
        # Single-pass: send everything at once
        diff_content, tool_results_text = _format_diff_for_files(files, tool_results)
        user_prompt = build_user_prompt(
            repo_full_name=pr_diff.repo_full_name,
            pr_number=pr_diff.pr_number,
            languages=languages,
            diff_content=diff_content,
            tool_results=tool_results_text,
        )

        logger.info("llm_call_started", provider=provider.name, model=provider.model, chunk="1/1")
        start = time.monotonic()

        response = await provider.generate(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            max_tokens=settings.llm_max_tokens,
        )

        elapsed = time.monotonic() - start
        logger.info("llm_call_completed", provider=provider.name, elapsed=f"{elapsed:.1f}s", tokens=response.output_tokens)

        llm_data = _parse_llm_json(response.text)
        return {**state, "llm_response": llm_data}

    # --- Chunked analysis ---
    chunks = [files[i:i + chunk_size] for i in range(0, len(files), chunk_size)]
    total_chunks = len(chunks)

    logger.info("chunked_analysis_started", total_files=len(files), chunks=total_chunks, chunk_size=chunk_size)

    all_comments: list[dict] = []
    rolling_summary = ""
    rolling_verdict = "approve"

    VERDICT_RANK = {"approve": 0, "comment": 1, "request_changes": 2}

    for idx, chunk_files in enumerate(chunks):
        chunk_num = idx + 1
        diff_content, tool_results_text = _format_diff_for_files(chunk_files, tool_results)
        chunk_filenames = [f.filename for f in chunk_files]

        if chunk_num == 1:
            # First chunk — use standard prompt
            user_prompt = build_user_prompt(
                repo_full_name=pr_diff.repo_full_name,
                pr_number=pr_diff.pr_number,
                languages=languages,
                diff_content=diff_content,
                tool_results=tool_results_text,
            )
        else:
            # Continuation chunk — include rolling summary + prior comments
            user_prompt = build_continuation_prompt(
                repo_full_name=pr_diff.repo_full_name,
                pr_number=pr_diff.pr_number,
                languages=languages,
                diff_content=diff_content,
                tool_results=tool_results_text,
                previous_summary=rolling_summary,
                previous_comments_summary=_summarise_comments(all_comments),
                chunk_number=chunk_num,
                total_chunks=total_chunks,
            )

        logger.info(
            "llm_call_started",
            provider=provider.name,
            model=provider.model,
            chunk=f"{chunk_num}/{total_chunks}",
            files=chunk_filenames,
        )
        start = time.monotonic()

        response = await provider.generate(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            max_tokens=settings.llm_max_tokens,
        )

        elapsed = time.monotonic() - start
        logger.info(
            "llm_call_completed",
            provider=provider.name,
            elapsed=f"{elapsed:.1f}s",
            tokens=response.output_tokens,
            chunk=f"{chunk_num}/{total_chunks}",
        )

        chunk_data = _parse_llm_json(response.text)

        # Collect new comments from this chunk
        chunk_comments = chunk_data.get("comments", [])
        if chunk_num == 1:
            all_comments.extend(chunk_comments)
        else:
            # Deduplicate: only add comments for files in THIS chunk
            # (LLM may re-emit prior comments since we asked for "all")
            existing_keys = {
                (c.get("file_path"), c.get("line"), c.get("title"))
                for c in all_comments
            }
            for c in chunk_comments:
                key = (c.get("file_path"), c.get("line"), c.get("title"))
                if key not in existing_keys:
                    all_comments.append(c)
                    existing_keys.add(key)

        # Update rolling summary and verdict
        rolling_summary = chunk_data.get("summary", rolling_summary)
        chunk_verdict = chunk_data.get("verdict", "comment")
        if VERDICT_RANK.get(chunk_verdict, 0) > VERDICT_RANK.get(rolling_verdict, 0):
            rolling_verdict = chunk_verdict

    logger.info(
        "chunked_analysis_completed",
        total_chunks=total_chunks,
        total_comments=len(all_comments),
        verdict=rolling_verdict,
    )

    # Merge into final LLM response
    merged_data = {
        "summary": rolling_summary,
        "verdict": rolling_verdict,
        "comments": all_comments,
    }

    return {**state, "llm_response": merged_data}


def _is_hallucinated_comment(c: dict) -> bool:
    """Detect LLM-hallucinated comments that reference sandbox paths or fake import errors."""
    body = c.get("body", "").lower()
    title = c.get("title", "").lower()
    file_path = c.get("file_path", "")

    # Hallmark: mentions /workspace/ path in body as if it's wrong
    if "/workspace/" in body and ("incorrect" in body or "file path" in body):
        return True

    # Hallmark: claims an import is "missing" but body just restates the existing code
    if title in ("missing import", "missing module") and "correct import statement should be" in body:
        return True

    # Hallmark: file_path still has /workspace/ prefix (LLM copied tool output)
    if file_path.startswith("/workspace/"):
        return True

    return False


async def finalise(state: ReviewState) -> ReviewState:
    """Convert LLM response into a ReviewResult."""
    llm_data = state.get("llm_response", {})
    tool_results = state.get("tool_results", [])

    # Process LLM comments — normalize paths and filter hallucinations
    raw_comments = llm_data.get("comments", [])
    filtered_out = 0
    comments = []
    for c in raw_comments:
        if _is_hallucinated_comment(c):
            filtered_out += 1
            continue

        # Normalize /workspace/ prefix if LLM copied it from tool output
        file_path = c.get("file_path", "")
        file_path = _normalize_tool_path(file_path)

        comments.append(
            ReviewComment(
                file_path=file_path,
                line=c.get("line"),
                severity=c.get("severity", "info"),
                title=c.get("title", ""),
                body=c.get("body", ""),
            )
        )

    if filtered_out:
        logger.info("hallucinated_comments_filtered", filtered=filtered_out, kept=len(comments))

    # Fallback: if LLM returned no comments but tools found issues, use tool findings
    if not comments and tool_results:
        for tr in tool_results:
            for finding in tr.findings:
                if _is_spurious_finding(finding):
                    continue

                comments.append(
                    ReviewComment(
                        file_path=_normalize_tool_path(finding.file_path),
                        line=finding.line,
                        severity=finding.severity,
                        title=finding.title,
                        body=f"[{tr.tool_name}] Line {finding.line}: {finding.message}",
                    )
                )
        logger.info("using_tool_findings_as_fallback", tool_comments=len(comments))

    # Cap comments
    max_comments = settings.max_comments_per_review
    if len(comments) > max_comments:
        comments = comments[:max_comments]

    # Compute stats
    severity_counts: dict[str, int] = {}
    for c in comments:
        severity_counts[c.severity] = severity_counts.get(c.severity, 0) + 1

    tool_finding_count = sum(len(tr.findings) for tr in tool_results)

    result = ReviewResult(
        summary=llm_data.get("summary", "Review complete."),
        verdict=llm_data.get("verdict", "comment"),
        comments=comments,
        stats={
            "total_comments": len(comments),
            "tool_findings": tool_finding_count,
            **severity_counts,
        },
    )

    logger.info("review_finalised", verdict=result.verdict, comments=len(result.comments))
    return {**state, "review_result": result}


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

def build_review_graph() -> StateGraph:
    """Build and compile the LangGraph state machine."""
    graph = StateGraph(ReviewState)

    graph.add_node("plan_tools", plan_tools)
    graph.add_node("run_tools", run_tools)
    graph.add_node("analyse_with_llm", analyse_with_llm)
    graph.add_node("finalise", finalise)

    graph.set_entry_point("plan_tools")
    graph.add_edge("plan_tools", "run_tools")
    graph.add_edge("run_tools", "analyse_with_llm")
    graph.add_edge("analyse_with_llm", "finalise")
    graph.add_edge("finalise", END)

    return graph


# Pre-compiled graph instance
_compiled_graph = build_review_graph().compile()


async def run_review_agent(pr_diff: PRDiff, repo_dir: str = "/tmp/repo") -> ReviewResult:
    """Entry point — run the full review pipeline on a PR diff."""
    initial_state: ReviewState = {"pr_diff": pr_diff, "repo_dir": repo_dir}  # type: ignore[typeddict-unknown-key]

    final_state = await _compiled_graph.ainvoke(initial_state)

    return final_state["review_result"]
