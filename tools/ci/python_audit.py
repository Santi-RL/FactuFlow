"""Auditoría completa con una excepción temporal para Pillow en FactuFlow."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parents[2] / "backend"
CVE = "CVE-2026-137940"
VERSION = "13.0.0"
EXPIRES = datetime(2027, 1, 22, tzinfo=timezone.utc)


def latest_pillow():
    # Detectar una nueva publicación aunque el aviso aún no enumere la corrección.
    with urlopen("https://pypi.org/pypi/pillow/json", timeout=15) as response:
        return json.load(response)["info"]["version"]


def check(report, status, now):
    dependencies = report["dependencies"]
    if not isinstance(dependencies, list) or not dependencies:
        raise ValueError("La auditoría no produjo un inventario válido.")

    findings = []
    for dep in dependencies:
        if (
            not isinstance(dep, dict)
            or "skip_reason" in dep
            or not dep.get("name")
            or not dep.get("version")
            or not isinstance(dep["vulns"], list)
        ):
            raise ValueError("La auditoría contiene dependencias sin verificar.")
        for issue in dep["vulns"]:
            identity = (dep["name"].lower(), dep["version"], issue["id"])
            print(*identity, "Versiones corregidas:", issue["fix_versions"])
            findings.append((identity, issue["fix_versions"]))

    if status == 0 and not findings:
        return 0
    if status != 1 or findings != [(("pillow", VERSION, CVE), [])]:
        print(
            "Auditoría bloqueada. Revisar los hallazgos y actualizar las dependencias."
        )
        return 1
    if now >= EXPIRES:
        print(f"Venció la excepción de {CVE}. Revisar Pillow antes de integrar.")
        return 1
    latest = latest_pillow()
    if latest != VERSION:
        print(
            f"PyPI publica Pillow {latest}. Revisar la corrección y retirar la excepción."
        )
        return 1

    print(
        f"::warning::Excepción temporal para Pillow {VERSION}, {CVE}. "
        f"Vence el {EXPIRES:%d/%m/%Y} a las 00:00 UTC. "
        "Actualizar en cuanto esté disponible la corrección."
    )
    return 0


def main():
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            "requirements-dev.txt",
            "--strict",
            "--format",
            "json",
        ],
        cwd=BACKEND,
        stdout=subprocess.PIPE,
    )
    try:
        return check(
            json.loads(result.stdout), result.returncode, datetime.now(timezone.utc)
        )
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(f"No se pudo verificar la auditoría de Python: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
