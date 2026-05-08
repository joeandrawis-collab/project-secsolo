import os, re, json, ast, requests
from parsers.base import BaseParser
from models import Package

PYPI_API = "https://pypi.org/pypi/{name}/json"
PYPI_VER_API = "https://pypi.org/pypi/{name}/{version}/json"

def _fetch_pypi(name: str, version: str = None) -> dict:
    url = PYPI_VER_API.format(name=name, version=version) if version else PYPI_API.format(name=name)
    try:
        r = requests.get(url, timeout=10)
        return r.json() if r.status_code == 200 else {}
    except Exception:
        return {}

def _pypi_to_package(name: str, version: str, is_direct: bool = True):
    data = _fetch_pypi(name, version)
    info = data.get("info", {})
    actual_version = info.get("version", version or "unknown")
    license_ = info.get("license") or "NOASSERTION"
    homepage = info.get("home_page") or info.get("project_url") or ""
    download_url = f"https://pypi.org/project/{name}/{actual_version}/"
    checksum = ""
    releases = data.get("urls", [])
    for rel in releases:
        if rel.get("packagetype") == "sdist":
            checksum = rel.get("digests", {}).get("sha256", "")
            break
    return Package(
        name=name, version=actual_version, ecosystem="pypi",
        license=license_, checksum=checksum, download_url=download_url,
        homepage=homepage, purl=f"pkg:pypi/{name.lower()}@{actual_version}",
        is_direct=is_direct,
    )

class PythonParser(BaseParser):
    name = "Python"

    def detect(self, directory: str) -> bool:
        indicators = ["requirements.txt", "pyproject.toml", "Pipfile",
                      "Pipfile.lock", "uv.lock", "setup.py", "setup.cfg"]
        if any(os.path.exists(os.path.join(directory, f)) for f in indicators):
            return True
        for root, _, files in os.walk(directory):
            if any(f.endswith(".py") for f in files):
                return True
        return False

    def parse(self, directory: str):
        packages = []
        req_file = os.path.join(directory, "requirements.txt")
        if os.path.exists(req_file):
            packages.extend(self._parse_requirements(req_file))
        piplock = os.path.join(directory, "Pipfile.lock")
        if os.path.exists(piplock) and not packages:
            packages.extend(self._parse_pipfile_lock(piplock))
        uvlock = os.path.join(directory, "uv.lock")
        if os.path.exists(uvlock) and not packages:
            packages.extend(self._parse_uv_lock(uvlock))
        if not packages:
            packages.extend(self._parse_imports(directory))
        return packages, None

    def _parse_requirements(self, path: str):
        pkgs = []
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                m = re.match(r"^([A-Za-z0-9_\-\.]+)\s*([><=!~^]+.*)?$", line)
                if not m:
                    continue
                name = m.group(1)
                constraint = m.group(2) or ""
                version = None
                pin = re.search(r"==([^\s,]+)", constraint)
                if pin:
                    version = pin.group(1)
                pkgs.append(_pypi_to_package(name, version, is_direct=True))
        return pkgs

    def _parse_pipfile_lock(self, path: str):
        pkgs = []
        with open(path) as f:
            data = json.load(f)
        for section in ("default", "develop"):
            for name, meta in data.get(section, {}).items():
                version = meta.get("version", "").lstrip("=")
                pkgs.append(_pypi_to_package(name, version or None, is_direct=True))
        return pkgs

    def _parse_uv_lock(self, path: str):
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        pkgs = []
        with open(path, "rb") as f:
            data = tomllib.load(f)
        for pkg_data in data.get("package", []):
            name = pkg_data.get("name", "")
            version = pkg_data.get("version", "unknown")
            pkgs.append(_pypi_to_package(name, version, is_direct=True))
        return pkgs

    def _parse_imports(self, directory: str):
        import sys
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else set()
        found = set()
        for root, _, files in os.walk(directory):
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                try:
                    with open(os.path.join(root, fname)) as f:
                        tree = ast.parse(f.read())
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                found.add(alias.name.split(".")[0])
                        elif isinstance(node, ast.ImportFrom) and node.module:
                            found.add(node.module.split(".")[0])
                except Exception:
                    pass
        pkgs = []
        for name in found:
            if name in stdlib or name.startswith("_"):
                continue
            pkg = _pypi_to_package(name, None, is_direct=True)
            if pkg.version != "unknown":
                pkgs.append(pkg)
        return pkgs