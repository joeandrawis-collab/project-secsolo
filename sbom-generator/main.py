# main.py
"""
SBOM Generator CLI
==================
Entry point for all subcommands.

Usage:
    python main.py scan   <project_dir> [options]
    python main.py sbom   <project_dir> [options]
    python main.py check  <project_dir> [options]
    python main.py all    <project_dir> [options]   ← runs everything at once

Each subcommand can also be run on a GitHub repo URL:
    python main.py scan https://github.com/user/repo
"""
import xml.etree.ElementTree as ET

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Lazy imports — the CLI still loads even if a teammate's module isn't done
# ---------------------------------------------------------------------------

def _import_parsers():
    try:
        from parsers.plugin_manager import detect_and_parse
        return detect_and_parse
    except ImportError as e:
        print(f"[warn] Parser module not available: {e}")
        return None

def _import_graph():
    try:
        from graph.dependency_graph import build_and_visualize
        return build_and_visualize
    except ImportError as e:
        print(f"[warn] Graph module not available: {e}")
        return None

def _import_vuln_scanner():
    try:
        from vulnerability.scanner import scan_vulnerabilities
        return scan_vulnerabilities
    except ImportError as e:
        print(f"[warn] Vulnerability scanner not available: {e}")
        return None

def _import_sbom_generator():
    try:
        from sbom.generator import generate_sbom
        return generate_sbom
    except ImportError as e:
        print(f"[warn] SBOM generator not available: {e}")
        return None

def _import_pdf_report():
    try:
        from reporting.pdf_report import generate_pdf_report
        return generate_pdf_report
    except ImportError as e:
        print(f"[warn] PDF report module not available: {e}")
        return None


# ---------------------------------------------------------------------------
# GitHub repo cloning helper
# ---------------------------------------------------------------------------

def _resolve_target(target: str) -> tuple[str, str | None]:
    """
    If target looks like a GitHub URL, clone it to a temp dir and return
    (local_path, temp_dir_to_cleanup). Otherwise return (target, None).
    """
    if target.startswith("http://") or target.startswith("https://"):
        if shutil.which("git") is None:
            print("[error] git is not installed — cannot clone remote repo.")
            sys.exit(1)
        tmp = tempfile.mkdtemp(prefix="sbom_clone_")
        print(f"[info] Cloning {target} → {tmp}")
        result = subprocess.run(
            ["git", "clone", "--depth", "1", target, tmp],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"[error] git clone failed:\n{result.stderr}")
            shutil.rmtree(tmp, ignore_errors=True)
            sys.exit(1)
        print(f"[info] Clone complete.")
        return tmp, tmp
    return target, None


def _cleanup(tmp_dir: str | None):
    if tmp_dir:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Output directory helper
# ---------------------------------------------------------------------------

def _prepare_output(output_dir: str) -> str:
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    return output_dir


# ---------------------------------------------------------------------------
# Subcommand: scan
# ---------------------------------------------------------------------------

def cmd_scan(args) -> list[dict] | None:
    """Detect ecosystem, parse dependencies, optionally build graph."""
    project_dir, tmp = _resolve_target(args.target)

    print(f"\n{'='*55}")
    print(f"  SCAN  →  {project_dir}")
    print(f"{'='*55}")

    detect_and_parse = _import_parsers()
    if detect_and_parse is None:
        print("[error] Cannot scan — parser module missing.")
        _cleanup(tmp)
        return None

    packages = detect_and_parse(project_dir)

    if not packages:
        print("[warn] No packages found.")
        _cleanup(tmp)
        return []

    print(f"[scan] Found {len(packages)} packages.")

    # Optionally save parsed packages as JSON for debugging / inter-module use
    out = _prepare_output(args.output)
    packages_path = os.path.join(out, "packages.json")
    with open(packages_path, "w") as f:
        # packages may be dataclasses/objects — convert to dict if needed
        serialisable = [p if isinstance(p, dict) else vars(p) for p in packages]
        json.dump(serialisable, f, indent=2, default=str)
    print(f"[scan] Packages saved → {packages_path}")

    # Dependency graph (if teammate's module is ready)
    if not args.no_graph:
        build_and_visualize = _import_graph()
        if build_and_visualize:
            graph_path = os.path.join(out, "dependency_graph")
            build_and_visualize(packages, output_path=graph_path)
            print(f"[scan] Graph saved → {graph_path}.pdf / .html")
        else:
            print("[scan] Skipping graph (module not available).")

    _cleanup(tmp)
    return packages


# ---------------------------------------------------------------------------
# Subcommand: sbom
# ---------------------------------------------------------------------------

def cmd_sbom(args) -> None:
    """Generate CycloneDX (and optionally SPDX) SBOMs."""
    project_dir, tmp = _resolve_target(args.target)

    print(f"\n{'='*55}")
    print(f"  SBOM  →  {project_dir}")
    print(f"{'='*55}")

    # Re-parse (or load from cached packages.json if scan was run first)
    packages = _load_or_parse(project_dir, args)
    if packages is None:
        _cleanup(tmp)
        return

    generate_sbom = _import_sbom_generator()
    if generate_sbom is None:
        print("[error] Cannot generate SBOM — module missing.")
        _cleanup(tmp)
        return

    out = _prepare_output(args.output)
    formats = args.format if args.format else ["cyclonedx"]

    for fmt in formats:
        result = generate_sbom(packages, fmt=fmt, output_dir=out,
                               project_name=args.project_name)
        print(f"[sbom] {fmt.upper()} SBOM saved → {result}")

    _cleanup(tmp)


# ---------------------------------------------------------------------------
# Subcommand: check (vulnerability scan + PDF report)
# ---------------------------------------------------------------------------

def cmd_check(args) -> list[dict] | None:
    """Query NVD/OSV for each package and generate a PDF vulnerability report."""
    project_dir, tmp = _resolve_target(args.target)

    print(f"\n{'='*55}")
    print(f"  CHECK →  {project_dir}")
    print(f"{'='*55}")

    packages = _load_or_parse(project_dir, args)
    if packages is None:
        _cleanup(tmp)
        return None

    scan_vulnerabilities = _import_vuln_scanner()
    if scan_vulnerabilities is None:
        print("[error] Cannot check — vulnerability scanner module missing.")
        _cleanup(tmp)
        return None

    sources = args.source if args.source else ["osv", "nvd"]
    print(f"[check] Querying {', '.join(s.upper() for s in sources)} ...")
    vulns = scan_vulnerabilities(packages, sources=sources)
    print(f"[check] Found {len(vulns)} vulnerabilities.")

    # Save raw JSON for reference
    out = _prepare_output(args.output)
    vulns_json_path = os.path.join(out, "vulnerabilities.json")
    with open(vulns_json_path, "w") as f:
        serialisable = [v if isinstance(v, dict) else vars(v) for v in vulns]
        json.dump(serialisable, f, indent=2, default=str)
    print(f"[check] Raw results saved → {vulns_json_path}")

    # PDF report
    generate_pdf_report = _import_pdf_report()
    if generate_pdf_report:
        pdf_path = os.path.join(out, "vulnerability_report.pdf")
        generate_pdf_report(
            [v if isinstance(v, dict) else vars(v) for v in vulns],
            output_path=pdf_path,
            project_name=args.project_name,
        )
    else:
        print("[check] Skipping PDF report (module not available).")

    _cleanup(tmp)
    return vulns


# ---------------------------------------------------------------------------
# Subcommand: all  (scan + sbom + check in one shot)
# ---------------------------------------------------------------------------

def cmd_all(args) -> None:
    """Run scan → sbom → check sequentially."""
    print(f"\n{'='*55}")
    print(f"  ALL   →  {args.target}")
    print(f"{'='*55}\n")

    project_dir, tmp = _resolve_target(args.target)
    # Rewrite args.target to the local path so sub-commands don't re-clone
    args.target = project_dir

    packages = cmd_scan(args)
    if packages is None:
        _cleanup(tmp)
        return

    # Persist packages so sbom/check can load them without re-parsing
    out = _prepare_output(args.output)
    _write_packages_cache(packages, out)
    args._cache_valid = True

    cmd_sbom(args)
    cmd_check(args)

    _cleanup(tmp)
    print(f"\n[all] ✅  Done. All outputs in → {os.path.abspath(out)}")


# ---------------------------------------------------------------------------
# Shared helper: parse or load cached packages
# ---------------------------------------------------------------------------

def _load_or_parse(project_dir: str, args) -> list | None:
    """
    Try to load packages.json from a previous scan run.
    Fall back to running the parser live.
    """
    cached = os.path.join(args.output, "packages.json")
    if os.path.exists(cached) and not getattr(args, "force_reparse", False) \
            and getattr(args, "_cache_valid", False):
        print(f"[info] Loading cached packages from {cached}")
        with open(cached) as f:
            return json.load(f)

    detect_and_parse = _import_parsers()
    if detect_and_parse is None:
        print("[error] Parser module missing and no cached packages.json found.")
        return None
    packages = detect_and_parse(project_dir)
    _write_packages_cache(packages, args.output)
    return packages

def _write_packages_cache(packages: list, output_dir: str):
    _prepare_output(output_dir)
    path = os.path.join(output_dir, "packages.json")
    with open(path, "w") as f:
        serialisable = [p if isinstance(p, dict) else vars(p) for p in packages]
        json.dump(serialisable, f, indent=2, default=str)


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sbom-gen",
        description="SBOM Generator — scan dependencies, generate SBOMs, check CVEs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py scan   ./my-python-project
  python main.py scan   https://github.com/user/repo
  python main.py sbom   ./my-project --format cyclonedx spdx
  python main.py check  ./my-project --source osv nvd
  python main.py all    ./my-project --project-name "MyApp v1.0"
        """,
    )

    # Shared options added to every subcommand
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "target",
        help="Path to project directory OR a GitHub repo URL.",
    )
    shared.add_argument(
        "-o", "--output",
        default="output",
        metavar="DIR",
        help="Directory to write all generated files (default: ./output).",
    )
    shared.add_argument(
        "-n", "--project-name",
        default="Unknown Project",
        metavar="NAME",
        help="Project name shown in reports and SBOMs.",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # ── scan ────────────────────────────────────────────────────────────────
    p_scan = sub.add_parser("scan", parents=[shared],
                            help="Detect ecosystem and extract dependencies.")
    p_scan.add_argument(
        "--no-graph", action="store_true",
        help="Skip dependency graph generation.",
    )
    p_scan.set_defaults(func=cmd_scan)

    # ── sbom ────────────────────────────────────────────────────────────────
    p_sbom = sub.add_parser("sbom", parents=[shared],
                            help="Generate SBOM in CycloneDX and/or SPDX format.")
    p_sbom.add_argument(
        "--format", nargs="+",
        choices=["cyclonedx", "spdx"],
        default=["cyclonedx"],
        metavar="FMT",
        help="SBOM format(s) to produce: cyclonedx, spdx (default: cyclonedx).",
    )
    p_sbom.set_defaults(func=cmd_sbom)

    # ── check ───────────────────────────────────────────────────────────────
    p_check = sub.add_parser("check", parents=[shared],
                             help="Scan for CVE vulnerabilities and generate PDF report.")
    p_check.add_argument(
        "--source", nargs="+",
        choices=["osv", "nvd"],
        default=["osv", "nvd"],
        metavar="SRC",
        help="CVE database(s) to query: osv, nvd (default: both).",
    )
    p_check.set_defaults(func=cmd_check)

    # ── all ─────────────────────────────────────────────────────────────────
    p_all = sub.add_parser("all", parents=[shared],
                           help="Run scan + sbom + check in one shot.")
    p_all.add_argument(
        "--no-graph", action="store_true",
        help="Skip dependency graph generation.",
    )
    p_all.add_argument(
        "--format", nargs="+",
        choices=["cyclonedx", "spdx"],
        default=["cyclonedx"],
        metavar="FMT",
        help="SBOM format(s): cyclonedx, spdx (default: cyclonedx).",
    )
    p_all.add_argument(
        "--source", nargs="+",
        choices=["osv", "nvd"],
        default=["osv", "nvd"],
        metavar="SRC",
        help="CVE database(s): osv, nvd (default: both).",
    )
    p_all.set_defaults(func=cmd_all)

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()