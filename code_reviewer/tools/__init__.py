"""Analysis tools — each wraps a CLI tool and normalises output to ToolResult."""

from code_reviewer.tools.base import BaseTool
from code_reviewer.tools.registry import get_tools_for_languages, TOOL_REGISTRY
