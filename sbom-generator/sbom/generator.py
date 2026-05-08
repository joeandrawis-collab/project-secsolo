# sbom/generator.py
import os
from models import Package, Vulnerability
from sbom.cyclonedx import generate_json, generate_xml

def generate_sbom(packages: list, fmt: str = "cyclonedx", output_dir: str = "output",
                  project_name: str = "Unknown Project") -> str:
    os.makedirs(output_dir, exist_ok=True)

    # Convert dicts back to Package objects if loaded from cache
    pkg_objects = []
    for p in packages:
        if isinstance(p, dict):
            pkg_objects.append(Package(**{k: v for k, v in p.items()
                                          if k in Package.__dataclass_fields__}))
        else:
            pkg_objects.append(p)

    if fmt == "cyclonedx":
        json_path = os.path.join(output_dir, "sbom.cdx.json")
        xml_path  = os.path.join(output_dir, "sbom.cdx.xml")
        generate_json(pkg_objects, output_path=json_path)
        generate_xml(pkg_objects,  output_path=xml_path)
        return json_path
    else:
        raise ValueError(f"Unsupported format: {fmt}")