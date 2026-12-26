import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from sheet_forge.evaluation_feed import select_artifact, valid_run, check, Evaluation, REPO, BRANCH
from sheet_forge.update import UpdateError

class EvaluationFeedTests(unittest.TestCase):
    def setUp(self):
        self.run={"id":123,"path":".github/workflows/test.yml","head_branch":BRANCH,"event":"pull_request","status":"completed","conclusion":"success","repository":{"full_name":REPO,"id":44,"private":True},"head_repository":{"full_name":REPO,"id":44},"head_sha":"a"*40}
        self.asset={"id":234,"name":"SheetForge-0.1.9-evaluation-setup","expired":False,"size_in_bytes":2000,"digest":"sha256:"+"a"*64,"expires_at":"2099-01-01T00:00:00Z","workflow_run":{"id":123,"repository_id":44,"head_repository_id":44,"head_branch":BRANCH,"head_sha":"a"*40}}
        self.now=datetime(2026,12,8,tzinfo=timezone.utc)
    def test_candidate(self):
        a=select_artifact(self.run,[self.asset],"0.1.8",self.now)
        self.assertIsInstance(a,Evaluation)
        self.assertEqual(a.version,"0.1.9")
        self.assertEqual(a.size,2000)
        self.assertEqual(a.url,f"https://github.com/{REPO}/actions/runs/123/artifacts/234")
        self.assertIsNone(select_artifact(self.run,[self.asset],"0.1.9",self.now))
        with self.assertRaises(UpdateError):select_artifact(self.run,[self.asset,self.asset],"0.1.8",self.now)
    def test_run_boundaries(self):
        for key,value in {"conclusion":"failure","status":"in_progress","event":"workflow_dispatch","head_branch":"other","path":".github/workflows/other.yml","head_repository":{"full_name":"other/repo","id":44}}.items():
            self.assertFalse(valid_run({**self.run,key:value}))
    def test_artifact_boundaries(self):
        for key,value in {"expired":True,"expires_at":"2020-01-01T00:00:00Z","digest":None,"size_in_bytes":0,"name":"SheetForge-0.1.9-portable","workflow_run":{**self.asset["workflow_run"],"head_sha":"b"*40}}.items():
            self.assertIsNone(select_artifact(self.run,[{**self.asset,key:value}],"0.1.8",self.now))
    def test_check_uses_fixed_feed(self):
        with patch("sheet_forge.evaluation_feed.inbox",return_value=None),patch("sheet_forge.evaluation_feed._json",side_effect=[{"workflow_runs":[self.run]},{"workflow_runs":[]},{"artifacts":[self.asset]}]) as reader:
            result=check("0.1.8")
        self.assertEqual(result.version,"0.1.9")
        self.assertEqual(reader.call_count,3)
        self.assertIn("branch=feature%2Fm1-m2-synthetic-core&event=pull_request",reader.call_args_list[0].args[0])
        self.assertIn("branch=main&event=push",reader.call_args_list[1].args[0])
        self.assertTrue(reader.call_args_list[0].args[0].startswith(f"repos/{REPO}/actions/workflows/test.yml/"))

    def test_extract_setup(self):
        import hashlib
        import tempfile
        import zipfile
        from pathlib import Path
        from sheet_forge.evaluation_feed import extract_setup
        candidate=select_artifact(self.run,[self.asset],"0.1.8",self.now)
        name="SheetForge-Setup-0.1.9.exe"
        data=b"synthetic executable placeholder"
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            def make(checksum, extra=False):
                with zipfile.ZipFile(d/"a.zip","w") as z:
                    z.writestr(name,data)
                    z.writestr("SETUP-SHA256.txt",checksum+"  "+name+"\n")
                    z.writestr("BUILD-INFO.json","{}")
                    z.writestr("SheetForge-synthetic-acceptance.xlsx",b"fixture")
                    if extra:z.writestr("../escape",b"x")
            make(hashlib.sha256(data).hexdigest())
            extract_setup(d/"a.zip",candidate,d/"setup.exe")
            self.assertEqual((d/"setup.exe").read_bytes(),data)
            make("b"*64)
            with self.assertRaises(UpdateError):extract_setup(d/"a.zip",candidate,d/"bad.exe")
            make(hashlib.sha256(data).hexdigest(),True)
            with self.assertRaises(UpdateError):extract_setup(d/"a.zip",candidate,d/"escape.exe")
