"""Dependency file parsers for various ecosystems."""

import json
import re
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class DependencyInfo:
    """A single dependency extracted from project files."""
    name: str
    version_spec: str = ""
    is_direct: bool = True
    ecosystem: str = ""  # "python" or "node"
    depth: int = 0  # 0 = direct, 1+ = transitive


@dataclass
class ProjectDeps:
    """All dependencies found in a project."""
    ecosystem: str
    direct: list[DependencyInfo] = field(default_factory=list)
    transitive: list[DependencyInfo] = field(default_factory=list)
    dep_graph: dict[str, list[str]] = field(default_factory=dict)

    @property
    def all_deps(self) -> list[DependencyInfo]:
        return self.direct + self.transitive


def _strip_extras(name: str) -> str:
    """Strip extras markers like 'package[extra]' -> 'package'."""
    return re.sub(r"\[.*?\]", "", name).strip()


def _normalize_python_name(name: str) -> str:
    """Normalize Python package names (PEP 503)."""
    return re.sub(r"[-_.]+", "-", _strip_extras(name)).lower()


def _parse_requirement_line(line: str) -> DependencyInfo | None:
    """Parse a single pip requirement line."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("-"):
        return None
    # Handle environment markers after ;
    line = line.split(";")[0].strip()
    # Split name from version spec
    match = re.match(r"^([a-zA-Z0-9_\-.\[\]]+)\s*(.*)", line)
    if not match:
        return None
    name = _normalize_python_name(match.group(1))
    version_spec = match.group(2).strip()
    return DependencyInfo(name=name, version_spec=version_spec, ecosystem="python")


def parse_requirements_txt(path: Path) -> list[DependencyInfo]:
    """Parse a requirements.txt file."""
    deps = []
    for line in path.read_text().splitlines():
        dep = _parse_requirement_line(line)
        if dep:
            deps.append(dep)
    return deps


def parse_pyproject_toml(path: Path) -> list[DependencyInfo]:
    """Parse dependencies from pyproject.toml (PEP 621 format)."""
    content = path.read_text()
    deps = []

    # Parse [project].dependencies
    in_deps = False
    bracket_depth = 0
    for line in content.splitlines():
        stripped = line.strip()
        if stripped == "dependencies = [":
            in_deps = True
            bracket_depth = 1
            continue
        if in_deps:
            if "]" in stripped:
                bracket_depth -= 1
                if bracket_depth == 0:
                    break
            # Extract quoted string
            match = re.search(r'"([^"]+)"', stripped)
            if not match:
                match = re.search(r"'([^']+)'", stripped)
            if match:
                dep = _parse_requirement_line(match.group(1))
                if dep:
                    deps.append(dep)
    return deps


def parse_setup_py(path: Path) -> list[DependencyInfo]:
    """Best-effort parse of setup.py install_requires."""
    content = path.read_text()
    deps = []
    match = re.search(r"install_requires\s*=\s*\[(.*?)\]", content, re.DOTALL)
    if match:
        for item in re.findall(r"""['"]([^'"]+)['"]""", match.group(1)):
            dep = _parse_requirement_line(item)
            if dep:
                deps.append(dep)
    return deps


def parse_pipfile(path: Path) -> list[DependencyInfo]:
    """Parse a Pipfile [packages] section."""
    content = path.read_text()
    deps = []
    in_packages = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped == "[packages]":
            in_packages = True
            continue
        if stripped.startswith("[") and in_packages:
            break
        if in_packages and "=" in stripped:
            name = stripped.split("=")[0].strip().strip('"').strip("'")
            dep = DependencyInfo(
                name=_normalize_python_name(name),
                ecosystem="python",
            )
            deps.append(dep)
    return deps


def parse_package_json(path: Path) -> list[DependencyInfo]:
    """Parse package.json dependencies."""
    data = json.loads(path.read_text())
    deps = []
    for section in ("dependencies", "devDependencies"):
        for name, version in data.get(section, {}).items():
            deps.append(DependencyInfo(
                name=name,
                version_spec=version,
                ecosystem="node",
            ))
    return deps


def parse_package_lock_json(path: Path) -> list[DependencyInfo]:
    """Parse package-lock.json for transitive dependencies."""
    data = json.loads(path.read_text())
    deps = []
    # lockfile v2/v3 uses "packages"
    packages = data.get("packages", {})
    for pkg_path, info in packages.items():
        if not pkg_path:  # root package
            continue
        # Extract package name from node_modules path
        parts = pkg_path.split("node_modules/")
        if parts:
            name = parts[-1]
            deps.append(DependencyInfo(
                name=name,
                version_spec=info.get("version", ""),
                is_direct=False,
                ecosystem="node",
            ))

    # lockfile v1 uses "dependencies"
    if not deps:
        lock_deps = data.get("dependencies", {})
        for name, info in lock_deps.items():
            deps.append(DependencyInfo(
                name=name,
                version_spec=info.get("version", ""),
                is_direct=False,
                ecosystem="node",
            ))
            # Nested deps
            for sub_name, sub_info in info.get("dependencies", {}).items():
                deps.append(DependencyInfo(
                    name=sub_name,
                    version_spec=sub_info.get("version", ""),
                    is_direct=False,
                    ecosystem="node",
                ))
    return deps


def resolve_python_transitive(direct_names: list[str], project_path: Path) -> list[DependencyInfo]:
    """Try to find transitive deps from pip freeze or pipdeptree output if available."""
    transitive = []

    # Check for a full requirements file that might include transitive deps
    full_req = project_path / "requirements-lock.txt"
    if not full_req.exists():
        full_req = project_path / "requirements.lock"
    if not full_req.exists():
        full_req = project_path / "requirements-frozen.txt"

    if full_req.exists():
        all_deps = parse_requirements_txt(full_req)
        direct_set = {n.lower() for n in direct_names}
        for dep in all_deps:
            if dep.name.lower() not in direct_set:
                dep.is_direct = False
                transitive.append(dep)

    return transitive


def detect_and_parse(project_path: Path) -> ProjectDeps:
    """Auto-detect project type and parse all dependencies."""
    project_path = Path(project_path)
    direct_deps: list[DependencyInfo] = []
    transitive_deps: list[DependencyInfo] = []
    ecosystem = ""

    # --- Python ecosystem ---
    req_txt = project_path / "requirements.txt"
    pyproject = project_path / "pyproject.toml"
    setup_py = project_path / "setup.py"
    pipfile = project_path / "Pipfile"

    if pyproject.exists():
        direct_deps.extend(parse_pyproject_toml(pyproject))
        ecosystem = "python"
    if req_txt.exists():
        parsed = parse_requirements_txt(req_txt)
        if not direct_deps:
            direct_deps.extend(parsed)
        ecosystem = "python"
    if setup_py.exists() and not direct_deps:
        direct_deps.extend(parse_setup_py(setup_py))
        ecosystem = "python"
    if pipfile.exists() and not direct_deps:
        direct_deps.extend(parse_pipfile(pipfile))
        ecosystem = "python"

    if ecosystem == "python":
        direct_names = [d.name for d in direct_deps]
        transitive_deps = resolve_python_transitive(direct_names, project_path)

    # --- Node ecosystem ---
    pkg_json = project_path / "package.json"
    pkg_lock = project_path / "package-lock.json"
    yarn_lock = project_path / "yarn.lock"

    if pkg_json.exists():
        node_direct = parse_package_json(pkg_json)
        if not ecosystem:
            ecosystem = "node"
            direct_deps = node_direct
        elif ecosystem == "python":
            # Mixed project — add node deps too
            direct_deps.extend(node_direct)

        # Transitive from lock file
        if pkg_lock.exists():
            all_lock = parse_package_lock_json(pkg_lock)
            direct_names = {d.name for d in node_direct}
            for dep in all_lock:
                if dep.name not in direct_names:
                    dep.is_direct = False
                    transitive_deps.append(dep)

    if not ecosystem:
        ecosystem = "unknown"

    # Deduplicate
    seen = set()
    deduped_direct = []
    for d in direct_deps:
        key = (d.name, d.ecosystem)
        if key not in seen:
            seen.add(key)
            deduped_direct.append(d)

    deduped_trans = []
    for d in transitive_deps:
        key = (d.name, d.ecosystem)
        if key not in seen:
            seen.add(key)
            deduped_trans.append(d)

    return ProjectDeps(
        ecosystem=ecosystem,
        direct=deduped_direct,
        transitive=deduped_trans,
    )
