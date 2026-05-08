from dataclasses import dataclass, field
from typing import Optional, List


@dataclass
class Package:
    name: str
    version: str
    ecosystem: str
    license: str = "NOASSERTION"
    checksum: str = ""
    download_url: str = ""
    homepage: str = ""
    purl: str = ""
    is_direct: bool = True
    dependencies: List[str] = field(default_factory=list)
@dataclass
class Vulnerability:
    cve_id: str
    severity: str = "UNKNOWN"
    cvss_score: float = 0.0
    description: str = ""
    affected_versions: str = ""
    fix_version: str = ""
    package_name: str = ""
    package_version: str = ""
    source: str = ""