#!/usr/bin/env python3
"""Génère pipeline-report/index.html pour le pipeline backend (Spring Boot).

Sources de données :
  - API Jenkins (wfapi)                : statut et durée de chaque stage
  - target/surefire-reports            : résultats des tests
  - target/site/jacoco/jacoco.csv      : couverture de code

Utilise uniquement la bibliothèque standard Python.
"""
import base64
import csv
import glob
import html
import json
import os
import urllib.request
import xml.etree.ElementTree as ET

# Les noms doivent être identiques aux stage('...') du Jenkinsfile
STAGES = [
    ("Checkout GitHub", "📥", "Récupère le code depuis GitHub."),
    ("Build & Tests", "🔨", "Compile, exécute les tests et génère la couverture JaCoCo."),
    ("SonarQube Analysis", "🔍", "Bugs, vulnérabilités et code smells."),
    ("Quality Gate", "✅", "Vérifie que le code respecte le seuil de qualité SonarQube."),
    ("Deploy to Nexus", "📦", "Publie le JAR sur Nexus (maven-releases)."),
    ("Docker Build Image", "🐳", "Construit l'image Docker (tags : numéro de build + latest)."),
    ("Docker Push Image", "🚀", "Pousse l'image sur Docker Hub."),
    ("Deploy with Docker Compose", "🧩", "Déploie PostgreSQL et le backend avec docker compose."),
    ("Smoke Test", "🩺", "Vérifie que l'application répond (/school/v3/api-docs)."),
]

COLORS = {
    "SUCCESS": "#2E7D32",
    "FAILED": "#C62828",
    "UNSTABLE": "#EF6C00",
    "ABORTED": "#6D4C41",
    "NOT_EXECUTED": "#757575",
    "UNKNOWN": "#757575",
}

BUILD_URL = os.environ.get("BUILD_URL", "")
BUILD_NUMBER = os.environ.get("BUILD_NUMBER", "?")
JOB_NAME = os.environ.get("JOB_NAME", "pipeline")
GIT_SHORT = os.environ.get("GIT_SHORT", "")


def fetch_stage_results():
    """Lit les stages du build courant via l'API Jenkins (wfapi)."""
    if not BUILD_URL:
        return {}
    req = urllib.request.Request(BUILD_URL + "wfapi/describe")
    user, token = os.environ.get("JENKINS_USER"), os.environ.get("JENKINS_TOKEN")
    if user and token:
        auth = base64.b64encode(f"{user}:{token}".encode()).decode()
        req.add_header("Authorization", f"Basic {auth}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
        return {s["name"]: s for s in data.get("stages", [])}
    except Exception as exc:  # pas bloquant : le rapport sera généré sans statuts
        print(f"[report] API Jenkins indisponible : {exc}")
        return {}


def read_tests():
    total = failed = skipped = 0
    for path in glob.glob("target/surefire-reports/*.xml"):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        total += int(root.get("tests", 0))
        failed += int(root.get("failures", 0)) + int(root.get("errors", 0))
        skipped += int(root.get("skipped", 0))
    return total, failed, skipped


def read_coverage():
    path = "target/site/jacoco/jacoco.csv"
    if not os.path.exists(path):
        return None
    missed = covered = 0
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            missed += int(row["INSTRUCTION_MISSED"])
            covered += int(row["INSTRUCTION_COVERED"])
    return round(100 * covered / (covered + missed), 1) if covered + missed else None


def fmt_duration(ms):
    secs = int(ms or 0) // 1000
    return f"{secs // 60}m {secs % 60:02d}s" if secs >= 60 else f"{secs}s"


def main():
    results = fetch_stage_results()
    total, failed, skipped = read_tests()
    coverage = read_coverage()

    cards = []
    for name, icon, desc in STAGES:
        info = results.get(name, {})
        status = info.get("status", "UNKNOWN")
        color = COLORS.get(status, COLORS["UNKNOWN"])
        cards.append(
            f'<div class="card" style="border-left:6px solid {color}">'
            f'<div class="title">{icon} {html.escape(name)}</div>'
            f'<div class="desc">{html.escape(desc)}</div>'
            f'<div class="meta"><span style="color:{color};font-weight:bold">{status}</span>'
            f' &middot; {fmt_duration(info.get("durationMillis"))}</div></div>'
        )

    cov_txt = f"{coverage} %" if coverage is not None else "n/a"
    page = f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<title>Pipeline Report #{html.escape(BUILD_NUMBER)}</title>
<style>
body {{ font-family: Arial, sans-serif; background:#f5f6f8; margin:0; padding:24px; }}
h1 {{ margin:0 0 4px; }} .sub {{ color:#666; margin-bottom:20px; }}
.kpis {{ display:flex; gap:12px; margin-bottom:20px; flex-wrap:wrap; }}
.kpi {{ background:#fff; padding:12px 20px; border-radius:8px; box-shadow:0 1px 3px #0002; }}
.kpi b {{ display:block; font-size:22px; }}
.card {{ background:#fff; padding:12px 16px; margin-bottom:10px; border-radius:8px; box-shadow:0 1px 3px #0002; }}
.title {{ font-weight:bold; }} .desc {{ color:#555; margin:4px 0; }} .meta {{ font-size:13px; }}
</style></head><body>
<h1>Pipeline Report – {html.escape(JOB_NAME)}</h1>
<div class="sub">Build #{html.escape(BUILD_NUMBER)} · commit {html.escape(GIT_SHORT)}</div>
<div class="kpis">
<div class="kpi"><b>{total}</b>Tests</div>
<div class="kpi"><b>{failed}</b>Échecs</div>
<div class="kpi"><b>{skipped}</b>Ignorés</div>
<div class="kpi"><b>{cov_txt}</b>Couverture JaCoCo</div>
</div>
{''.join(cards)}
</body></html>"""

    os.makedirs("pipeline-report", exist_ok=True)
    with open("pipeline-report/index.html", "w", encoding="utf-8") as f:
        f.write(page)
    print("[report] pipeline-report/index.html généré")


if __name__ == "__main__":
    main()