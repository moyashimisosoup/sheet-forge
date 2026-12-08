"""Authenticated CI evaluation discovery; never downloads or executes unsigned code.

Only a fixed repository/workflow/branch and successful runs. Browser-mediated
manual installation is distinct from pinned, signed Release updates.
"""
from dataclasses import dataclass
from datetime import datetime,timezone
import json
import re
from . import private_feed
from .update import UpdateError, high_water, version_tuple, LIMIT, inbox

REPO=private_feed.REPO
BRANCH="feature/m1-m2-synthetic-core"
WORKFLOW=".github/workflows/test.yml"
RUNS_URL=f"https://github.com/{REPO}/actions/workflows/test.yml"
NAME=re.compile(r"SheetForge-((?:0|[1-9][0-9]?)\.(?:0|[1-9][0-9]?)\.(?:0|[1-9][0-9]?))-evaluation-setup\Z",re.ASCII)
SHA=re.compile(r"[a-f0-9]{40}\Z")
DIGEST=re.compile(r"sha256:[a-f0-9]{64}\Z")
def identifier(v):return type(v) is int and 0<v<10**16

@dataclass(frozen=True)
class Evaluation:
    version: str
    run_id: int
    artifact_id: int
    digest: str
    @property
    def url(self):
        return f"https://github.com/{REPO}/actions/runs/{self.run_id}/artifacts/{self.artifact_id}"

def valid_run(run):
    if not isinstance(run,dict):return False
    repo=run.get("repository"); source=run.get("head_repository")
    if not isinstance(repo,dict) or not isinstance(source,dict):return False
    return (identifier(run.get("id")) and run.get("path")==WORKFLOW
            and (run.get("head_branch"),run.get("event")) in {(BRANCH,"pull_request"),("main","push")}
            and run.get("status")=="completed" and run.get("conclusion")=="success"
            and repo.get("full_name")==REPO and source.get("full_name")==REPO
            and identifier(repo.get("id")) and source.get("id")==repo["id"]
            and repo.get("private") is True and isinstance(run.get("head_sha"),str)
            and bool(SHA.fullmatch(run["head_sha"])))

def select_artifact(run, artifacts, current, now=None):
    if not valid_run(run):return None
    if not isinstance(artifacts,list) or len(artifacts)>100:raise UpdateError("Invalid evaluation metadata")
    now=now or datetime.now(timezone.utc)
    choices=[]
    for a in artifacts:
        if not isinstance(a,dict):continue
        m=NAME.fullmatch(a["name"]) if isinstance(a.get("name"),str) else None
        if not m or version_tuple(m.group(1))<=version_tuple(current):continue
        if not identifier(a.get("id")) or a.get("expired") is not False or type(a.get("size_in_bytes")) is not int or not 0<a["size_in_bytes"]<=LIMIT:continue
        if not isinstance(a.get("digest"),str) or not DIGEST.fullmatch(a["digest"]):continue
        meta=a.get("workflow_run")
        if not isinstance(meta,dict) or (meta.get("id"),meta.get("repository_id"),meta.get("head_repository_id"),meta.get("head_branch"),meta.get("head_sha"))!=(run["id"],run["repository"]["id"],run["repository"]["id"],run["head_branch"],run["head_sha"]):continue
        try:
            if datetime.fromisoformat(a["expires_at"].replace("Z","+00:00"))<=now:continue
        except (KeyError,ValueError,TypeError,AttributeError):continue
        choices.append(Evaluation(m.group(1),run["id"],a["id"],a["digest"]))
    if len(choices)>1:raise UpdateError("Ambiguous evaluation package")
    return choices[0] if choices else None

def _json(path,folder):
    data=json.loads(private_feed._run(["api","--hostname","github.com",path],folder,timeout=12))
    if not isinstance(data,dict):raise UpdateError("Invalid evaluation metadata")
    return data

def check(current=None):
    current=high_water() if current is None else current
    folder=inbox()
    # Bounded scan: the latest three successful runs for the fixed workflow.
    data=_json(f"repos/{REPO}/actions/workflows/test.yml/runs?status=success&per_page=3",folder)
    runs=data.get("workflow_runs")
    if not isinstance(runs,list) or len(runs)>3:raise UpdateError("Invalid evaluation runs")
    found=[]
    for run in runs:
        if not valid_run(run):continue
        data=_json(f"repos/{REPO}/actions/runs/{run['id']}/artifacts?per_page=100",folder)
        a=select_artifact(run,data.get("artifacts"),current)
        if a:found.append(a)
    return max(found,key=lambda a:(version_tuple(a.version),a.run_id)) if found else None
