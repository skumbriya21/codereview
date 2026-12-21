"""Запуск ruff, pylint и flake8 и приведение результатов к единому формату."""
import json
import os
import subprocess
import sys
from pathlib import Path

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
MAX_ISSUES = 2000


def _run(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-m", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    return result.stdout  # ненулевой код возврата = найдены замечания, это не ошибка


def _rel(path: str, cwd: Path) -> str:
    p = path
    if os.path.isabs(p):
        p = os.path.relpath(p, cwd)
    return p.replace("\\", "/").removeprefix("./")


def _issue(tool, file, line, col, code, message, severity) -> dict:
    return {
        "tool": tool, "file": file, "line": int(line or 0), "column": int(col or 0),
        "code": code, "message": message.strip(), "severity": severity,
    }


def run_ruff(cwd: Path) -> list[dict]:
    out = _run(["ruff", "check", ".", "--output-format=json", "--no-cache",
                "--select", "E,F,W,B,S,N,C90"], cwd)
    try:
        data = json.loads(out or "[]")
    except json.JSONDecodeError:
        return []
    issues = []
    for item in data:
        code = item.get("code") or ""
        sev = "error" if code.startswith(("F", "E9", "S")) else "warning"
        loc = item.get("location", {})
        issues.append(_issue("ruff", _rel(item["filename"], cwd), loc.get("row"),
                             loc.get("column"), code, item["message"], sev))
    return issues


def run_pylint(cwd: Path) -> list[dict]:
    out = _run(["pylint", ".", "--recursive=y", "--output-format=json",
                "--disable=import-error"], cwd)
    try:
        data = json.loads(out or "[]")
    except json.JSONDecodeError:
        return []
    sev_map = {"fatal": "error", "error": "error", "warning": "warning"}
    return [
        _issue("pylint", _rel(i["path"], cwd), i.get("line"), i.get("column"),
               i.get("message-id", ""), f'{i["message"]} ({i.get("symbol", "")})',
               sev_map.get(i.get("type"), "info"))
        for i in data
    ]


def run_flake8(cwd: Path) -> list[dict]:
    out = _run(["flake8", ".", "--max-line-length=100",
                "--format=%(path)s:%(row)d:%(col)d:%(code)s:%(text)s"], cwd)
    issues = []
    for line in out.splitlines():
        parts = line.split(":", 4)
        if len(parts) < 5:
            continue
        path, row, col, code, text = parts
        sev = "error" if code.startswith(("F", "E9")) else "warning" if code[:1] in "EW" else "info"
        issues.append(_issue("flake8", _rel(path, cwd), row, col, code, text, sev))
    return issues


def merge_issues(*groups: list[dict]) -> list[dict]:
    """Объединяет замечания; ruff и flake8 часто сообщают одно и то же (одинаковые коды)."""
    seen, merged = set(), []
    for group in groups:
        for issue in group:
            key = (issue["file"], issue["line"], issue["code"])
            if key in seen:
                continue
            seen.add(key)
            merged.append(issue)
    merged.sort(key=lambda i: (SEVERITY_ORDER[i["severity"]], i["file"], i["line"]))
    return merged


def compute_score(issues: list[dict], total_lines: int) -> int:
    """Эвристическая оценка 0..100: штраф на 100 строк кода."""
    weights = {"error": 3.0, "warning": 1.0, "info": 0.3}
    penalty = sum(weights[i["severity"]] for i in issues)
    density = penalty / max(total_lines, 1) * 100
    return max(0, round(100 - density * 2))


def analyze(cwd: Path) -> dict:
    files = list(cwd.rglob("*.py"))
    total_lines = 0
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            total_lines += sum(1 for _ in fh)

    per_tool = {
        "ruff": run_ruff(cwd),
        "pylint": run_pylint(cwd),
        "flake8": run_flake8(cwd),
    }
    issues = merge_issues(*per_tool.values())
    return {
        "metrics": {
            "files": len(files),
            "lines": total_lines,
            "errors": sum(i["severity"] == "error" for i in issues),
            "warnings": sum(i["severity"] == "warning" for i in issues),
            "info": sum(i["severity"] == "info" for i in issues),
            "by_tool": {name: len(items) for name, items in per_tool.items()},
            "score": compute_score(issues, total_lines),
        },
        "issues": issues[:MAX_ISSUES],
    }
