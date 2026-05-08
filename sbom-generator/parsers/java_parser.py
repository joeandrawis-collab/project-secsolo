import os, re, requests
from xml.etree import ElementTree as ET
from parsers.base import BaseParser
from models import Package

MAVEN_API = "https://search.maven.org/solrsearch/select"
MAVEN_POM = "https://repo1.maven.org/maven2/{group}/{artifact}/{version}/{artifact}-{version}.pom"

def _group_path(group_id: str) -> str:
    return group_id.replace(".", "/")

def _fetch_maven_meta(group_id: str, artifact_id: str, version: str = None) -> dict:
    """Fetch metadata from Maven Central search API."""
    q = f"g:{group_id} AND a:{artifact_id}"
    if version:
        q += f" AND v:{version}"
    try:
        r = requests.get(MAVEN_API, params={"q": q, "rows": 1, "wt": "json"}, timeout=10)
        docs = r.json().get("response", {}).get("docs", [])
        return docs[0] if docs else {}
    except Exception:
        return {}

def _fetch_pom(group_id: str, artifact_id: str, version: str) -> ET.Element | None:
    url = MAVEN_POM.format(
        group=_group_path(group_id),
        artifact=artifact_id,
        version=version,
    )
    try:
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            return ET.fromstring(r.text)
    except Exception:
        pass
    return None

def _maven_to_package(group_id: str, artifact_id: str, version: str, is_direct: bool = True) -> Package:
    meta = _fetch_maven_meta(group_id, artifact_id, version)
    actual_version = version or meta.get("latestVersion", "unknown")
    name = f"{group_id}:{artifact_id}"
    download_url = (
        f"https://repo1.maven.org/maven2/{_group_path(group_id)}"
        f"/{artifact_id}/{actual_version}/"
    )
    return Package(
        name=name,
        version=actual_version,
        ecosystem="maven",
        license="NOASSERTION",
        checksum="",
        download_url=download_url,
        homepage=f"https://search.maven.org/artifact/{group_id}/{artifact_id}/{actual_version}/jar",
        purl=f"pkg:maven/{group_id}/{artifact_id}@{actual_version}",
        is_direct=is_direct,
    )

def _resolve_pom_deps(group_id: str, artifact_id: str, version: str, visited: set) -> list[Package]:
    """Resolve transitive deps by fetching parent POM files."""
    key = f"{group_id}:{artifact_id}:{version}"
    if key in visited:
        return []
    visited.add(key)

    root = _fetch_pom(group_id, artifact_id, version)
    if root is None:
        return []

    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    # Try with and without namespace
    deps_elem = root.find("m:dependencies", ns) or root.find("dependencies")
    if deps_elem is None:
        return []

    transitive = []
    for dep in deps_elem:
        g = (dep.find("m:groupId", ns) or dep.find("groupId"))
        a = (dep.find("m:artifactId", ns) or dep.find("artifactId"))
        v = (dep.find("m:version", ns) or dep.find("version"))
        scope = (dep.find("m:scope", ns) or dep.find("scope"))

        if scope is not None and scope.text in ("test", "provided", "system"):
            continue
        if g is None or a is None:
            continue

        g_text = g.text or ""
        a_text = a.text or ""
        v_text = v.text if v is not None else None

        # Skip property placeholders like ${project.version}
        if v_text and v_text.startswith("${"):
            v_text = None

        pkg = _maven_to_package(g_text, a_text, v_text or "unknown", is_direct=False)
        transitive.append(pkg)
    return transitive

class JavaParser(BaseParser):
    name = "Java"

    def detect(self, directory: str) -> bool:
        indicators = ["pom.xml", "build.gradle", "build.gradle.kts"]
        if any(os.path.exists(os.path.join(directory, f)) for f in indicators):
            return True
        # Fallback: .java files
        for root, _, files in os.walk(directory):
            if any(f.endswith(".java") for f in files):
                return True
        return False

    def parse(self, directory: str) -> list[Package]:
        packages = []
        pom_file = os.path.join(directory, "pom.xml")
        if os.path.exists(pom_file):
            packages.extend(self._parse_pom(pom_file))

        gradle_file = os.path.join(directory, "build.gradle")
        if os.path.exists(gradle_file) and not packages:
            packages.extend(self._parse_gradle(gradle_file))

        if not packages:
            packages.extend(self._parse_java_imports(directory))

        return packages

    def _parse_pom(self, path: str) -> list[Package]:
        tree = ET.parse(path)
        root = tree.getroot()

        # Handle optional Maven namespace
        ns_match = re.match(r"\{(.+)\}", root.tag)
        ns = {"m": ns_match.group(1)} if ns_match else {}
        prefix = "m:" if ns else ""

        def find(elem, tag):
            el = elem.find(f"{prefix}{tag}", ns)
            return el.text.strip() if el is not None and el.text else None

        # Collect properties for variable substitution
        props = {}
        props_elem = root.find(f"{prefix}properties", ns)
        if props_elem is not None:
            for child in props_elem:
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                props[tag] = child.text or ""

        def resolve(val: str | None) -> str | None:
            if val and val.startswith("${") and val.endswith("}"):
                key = val[2:-1]
                return props.get(key, val)
            return val

        pkgs = []
        deps_elem = root.find(f"{prefix}dependencies", ns)
        if deps_elem is None:
            return pkgs

        visited = set()
        for dep in deps_elem:
            g = resolve(find(dep, "groupId"))
            a = resolve(find(dep, "artifactId"))
            v = resolve(find(dep, "version"))
            scope = find(dep, "scope")

            if scope in ("test", "provided", "system"):
                continue
            if not g or not a:
                continue

            pkg = _maven_to_package(g, a, v or "unknown", is_direct=True)
            # Resolve transitive
            trans = _resolve_pom_deps(g, a, pkg.version, visited)
            pkg.dependencies = [t.name for t in trans]
            pkgs.append(pkg)
            pkgs.extend(trans)

        return pkgs

    def _parse_gradle(self, path: str) -> list[Package]:
        """Basic Gradle parser using regex."""
        pkgs = []
        pattern = re.compile(
            r"""(?:implementation|api|compile|testImplementation|runtimeOnly)\s*['"]([\w\.\-]+):([\w\.\-]+):([\w\.\-]+)['"]"""
        )
        with open(path) as f:
            content = f.read()
        for m in pattern.finditer(content):
            g, a, v = m.group(1), m.group(2), m.group(3)
            pkg = _maven_to_package(g, a, v, is_direct=True)
            pkgs.append(pkg)
        return pkgs

    def _parse_java_imports(self, directory: str) -> list[Package]:
        """Fallback: extract import statements from .java files."""
        found = set()
        import_re = re.compile(r"^import\s+([\w\.]+);")
        for root, _, files in os.walk(directory):
            for fname in files:
                if not fname.endswith(".java"):
                    continue
                try:
                    with open(os.path.join(root, fname)) as f:
                        for line in f:
                            m = import_re.match(line.strip())
                            if m:
                                parts = m.group(1).split(".")
                                if len(parts) >= 2:
                                    found.add(f"{parts[0]}.{parts[1]}")
                except Exception:
                    pass
        # Can't resolve these to real versions without more info, return minimal
        pkgs = []
        known_skip = {"java", "javax", "sun", "com.sun", "org.xml", "org.w3c"}
        for imp in found:
            if any(imp.startswith(s) for s in known_skip):
                continue
            pkgs.append(Package(name=imp, version="unknown", ecosystem="maven"))
        return pkgs
