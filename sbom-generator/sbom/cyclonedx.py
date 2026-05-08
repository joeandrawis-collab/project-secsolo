import json
import uuid
from datetime import datetime, timezone
from xml.etree import ElementTree as ET
from xml.dom import minidom
from models import Package, Vulnerability

SCHEMA_VERSION = "1.7"
BOM_NS = "http://cyclonedx.org/schema/bom/1.7"

def _make_component(pkg: Package) -> dict:
    component = {
        "type": "library",
        "name": pkg.name,
        "version": pkg.version,
        "purl": pkg.purl,
        "licenses": [{"license": {"name": pkg.license}}] if pkg.license else [],
        "hashes": [],
        "externalReferences": [],
    }
    if pkg.checksum:
        component["hashes"].append({"alg": "SHA-256", "content": pkg.checksum})
    if pkg.download_url:
        component["externalReferences"].append({
            "type": "distribution",
            "url": pkg.download_url,
        })
    if pkg.homepage:
        component["externalReferences"].append({
            "type": "website",
            "url": pkg.homepage,
        })
    return component

def _make_dependency(pkg: Package) -> dict:
    return {
        "ref": pkg.purl,
        "dependsOn": pkg.dependencies,
    }

def generate_json(packages: list[Package], vulnerabilities: list[Vulnerability] = None,
                  output_path: str = "sbom.cdx.json") -> str:
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": SCHEMA_VERSION,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [{"name": "sbom-generator", "version": "1.0.0"}],
        },
        "components": [_make_component(p) for p in packages],
        "dependencies": [_make_dependency(p) for p in packages],
    }

    # Add vulnerabilities section if provided
    if vulnerabilities:
        bom["vulnerabilities"] = []
        for v in vulnerabilities:
            bom["vulnerabilities"].append({
                "id": v.cve_id,
                "ratings": [{"severity": v.severity.lower(), "score": v.cvss_score}],
                "description": v.description,
                "affects": [{"ref": next(
                    (p.purl for p in packages if p.name == v.package_name), v.package_name
                )}],
                "recommendation": f"Upgrade to fixed version: {v.fixed_version}",
            })

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(bom, f, indent=2)
    print(f"CycloneDX JSON SBOM saved to: {output_path}")
    return output_path

def generate_xml(packages: list[Package], vulnerabilities: list[Vulnerability] = None,
                 output_path: str = "sbom.cdx.xml") -> str:
    ET.register_namespace("", BOM_NS)
    bom = ET.Element("bom", {
        "xmlns": BOM_NS,
        "version": "1",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    })

    # Metadata
    meta = ET.SubElement(bom, "metadata")
    ts = ET.SubElement(meta, "timestamp")
    ts.text = datetime.now(timezone.utc).isoformat()
    tools = ET.SubElement(meta, "tools")
    tool = ET.SubElement(tools, "tool")
    ET.SubElement(tool, "name").text = "sbom-generator"
    ET.SubElement(tool, "version").text = "1.0.0"

    # Components
    components = ET.SubElement(bom, "components")
    for pkg in packages:
        comp = ET.SubElement(components, "component", type="library")
        ET.SubElement(comp, "name").text = pkg.name
        ET.SubElement(comp, "version").text = pkg.version
        ET.SubElement(comp, "purl").text = pkg.purl
        if pkg.license:
            licenses = ET.SubElement(comp, "licenses")
            lic = ET.SubElement(licenses, "license")
            ET.SubElement(lic, "name").text = pkg.license
        if pkg.checksum:
            hashes = ET.SubElement(comp, "hashes")
            h = ET.SubElement(hashes, "hash", alg="SHA-256")
            h.text = pkg.checksum
        if pkg.download_url or pkg.homepage:
            refs = ET.SubElement(comp, "externalReferences")
            if pkg.download_url:
                ref = ET.SubElement(refs, "reference", type="distribution")
                ET.SubElement(ref, "url").text = pkg.download_url
            if pkg.homepage:
                ref = ET.SubElement(refs, "reference", type="website")
                ET.SubElement(ref, "url").text = pkg.homepage

    # Dependencies
    deps_elem = ET.SubElement(bom, "dependencies")
    for pkg in packages:
        dep = ET.SubElement(deps_elem, "dependency", ref=pkg.purl)
        for child_name in pkg.dependencies:
            ET.SubElement(dep, "dependency", ref=child_name)

    # Vulnerabilities
    if vulnerabilities:
        vulns_elem = ET.SubElement(bom, "vulnerabilities")
        for v in vulnerabilities:
            vuln = ET.SubElement(vulns_elem, "vulnerability", {"bom-ref": v.cve_id})
            ET.SubElement(vuln, "id").text = v.cve_id
            ratings = ET.SubElement(vuln, "ratings")
            rating = ET.SubElement(ratings, "rating")
            ET.SubElement(rating, "severity").text = v.severity.lower()
            ET.SubElement(rating, "score").text = str(v.cvss_score)
            ET.SubElement(vuln, "description").text = v.description

    # Pretty print
    raw = ET.tostring(bom, encoding="unicode")
    pretty = minidom.parseString(raw).toprettyxml(indent="  ")
    # Remove extra XML declaration added by minidom
    lines = pretty.split("\n")[1:]
    pretty = "\n".join(lines)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(pretty)
    print(f"CycloneDX XML SBOM saved to: {output_path}")
    return output_path