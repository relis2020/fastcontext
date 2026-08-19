import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .tool import Tool
from .utils import AG_PATH

# Directory containing rule templates (track.yml / load.yml); override with env FC_ASTG_RULES_DIR.
_RULES_DIR = os.getenv("FC_ASTG_RULES_DIR", str(Path(__file__).parent / "rules"))

# Exclude duplicated simulation copies; matches the manual workflow.
_SIM_EXCLUDE = os.getenv("FC_ASTG_SIM_EXCLUDE", "!sim*/")


def _load_template(kind: str) -> str:
    tpl = Path(_RULES_DIR) / f"{kind}.yml"
    if not tpl.exists():
        raise FileNotFoundError(
            f"Rule template `{tpl}` not found. "
            f"Set FC_ASTG_RULES_DIR to a directory containing `{kind}.yml`."
        )
    return tpl.read_text(encoding="utf-8")


def _run_astgrep(command: Sequence[str], cwd: str, timeout: int = 30) -> str:
    try:
        proc = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return f"<system-reminder>Command timed out after {timeout}s</system-reminder>"

    if proc.returncode == 0:
        return proc.stdout if isinstance(proc.stdout, str) else proc.stdout.decode("utf-8", errors="replace")
    return proc.stderr if isinstance(proc.stderr, str) else proc.stderr.decode("utf-8", errors="replace")


def _check_path(path: str, cwd: str) -> str | None:
    """Return an error message if path is invalid or outside cwd, else None."""
    p = Path(path)
    if not p.exists():
        return f"<system-reminder>Error: path `{path}` does not exist.</system-reminder>"
    if not p.resolve().is_relative_to(Path(cwd).resolve()):
        return f"<system-reminder>Permission error: `{path}` is not within the working directory `{cwd}`</system-reminder>"
    return None


class OutlineTool(Tool):
    name = "Outline"
    description: str = Tool.load_desc(Path(__file__).parent / "outline.md")
    parameters = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File or directory to outline. Defaults to the current working directory.",
            },
        },
        "required": ["path"],
    }

    async def call(self, parameters: str, **kwargs) -> str:
        params: dict = json.loads(parameters)
        cwd = kwargs.get("cwd", str(Path.cwd()))
        path = str(params.get("path", cwd))

        error = _check_path(path, cwd)
        if error:
            return error

        command = [
            str(AG_PATH),
            "outline",
            "--globs",
            _SIM_EXCLUDE,
            "--lang",
            "verilog",
            "--view",
            "expanded",
            path,
        ]
        output = _run_astgrep(command, cwd)
        if not output.strip():
            return "No matches found"
        return output


class _ScanTargetTool(Tool):
    """Base class for Track/Load: substitute the target into a rule template and run a scan."""

    kind: str = ""  # rule template name: "track" or "load"

    parameters = {
        "type": "object",
        "properties": {
            "target": {
                "type": "string",
                "description": "Exact target name to trace (signal, module, or port).",
            },
            "path": {
                "type": "string",
                "description": "File or directory to explore. Defaults to the current working directory.",
            },
        },
        "required": ["target"],
    }

    def _rule_content(self, target: str) -> str:
        template = _load_template(self.kind)
        return template.replace("memmux", target)

    async def call(self, parameters: str, **kwargs) -> str:
        params: dict = json.loads(parameters)
        cwd = kwargs.get("cwd", str(Path.cwd()))
        target = params.get("target")
        path = str(params.get("path", cwd))

        if not target:
            return "<system-reminder>Error: `target` is required.</system-reminder>"

        error = _check_path(path, cwd)
        if error:
            return error

        try:
            content = self._rule_content(target)
        except FileNotFoundError as e:
            return f"<system-reminder>Error: {e}</system-reminder>"

        fd, tmp_path = tempfile.mkstemp(suffix=".yml", prefix=f"astg_{self.kind}_")
        os.close(fd)
        try:
            with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
            command = [
                str(AG_PATH),
                "scan",
                "--rule",
                tmp_path,
                "--globs",
                _SIM_EXCLUDE,
                path,
            ]
            output = _run_astgrep(command, cwd)
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

        if not output.strip():
            return "No matches found"
        return output


class TrackTool(_ScanTargetTool):
    name = "Track"
    description: str = Tool.load_desc(Path(__file__).parent / "track.md")
    kind = "track"


class LoadTool(_ScanTargetTool):
    name = "Load"
    description: str = Tool.load_desc(Path(__file__).parent / "load.md")
    kind = "load"
