import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from sheet_forge import private_feed
from sheet_forge.private_feed import choose,asset,verify_file
from sheet_forge.update import UpdateError
from sheet_forge.launcher import choose_activation

SECRET="gho_SYNTHETICxNOTxAxREALxCREDENTIAL"

class SignInTests(unittest.TestCase):
    """The owner's sign-in reaches only the CLI process that needs it."""
    def call(self, token, answer=(0,b"{}")):
        # Keep only what is checked: a failing assertion must not print the real environment.
        seen=[]
        def run(args,**options):
            seen.append((args,options["env"].get("GH_TOKEN"),"GH_CONFIG_DIR" in options["env"]))
            if args[1:3]==["auth","token"]:
                if isinstance(token,Exception):raise token
                return subprocess.CompletedProcess(args,*token)
            return subprocess.CompletedProcess(args,*answer)
        before=hash(frozenset(os.environ.items()))
        with patch.object(private_feed,"cli_path",return_value=Path("gh.exe")),patch("subprocess.run",side_effect=run):
            try:result=private_feed._run(["api","x"],".")
            except UpdateError as error:result=error
        self.assertTrue(hash(frozenset(os.environ.items()))==before,"environment changed")
        return result,seen
    def test_owner_account_is_used(self):
        with patch.dict(os.environ,{"GH_TOKEN":"other","GH_CONFIG_DIR":"elsewhere"}):
            _,seen=self.call((0,SECRET.encode()+b"\n"))
        self.assertEqual(seen[0][0][1:],["auth","token","--hostname","github.com","--user","moyashimisosoup"])
        self.assertIsNone(seen[0][1])
        self.assertEqual(seen[1][1],SECRET)
        self.assertFalse(seen[0][2] or seen[1][2])
        self.assertFalse([a for args,_,_ in seen for a in args if SECRET in a])
    def test_default_account_without_that_sign_in(self):
        for token in ((1,b""),(0,b""),(0,b"two words here, not a credential"),(0,b"a"*2000),(0,SECRET.encode()+b"\nX=1"),OSError(),subprocess.TimeoutExpired("gh",12)):
            result,seen=self.call(token)
            self.assertEqual(result,b"{}")
            self.assertIsNone(seen[1][1])
    def test_failure_does_not_reveal_it(self):
        error,_=self.call((0,SECRET.encode()),(1,SECRET.encode()))
        self.assertIsInstance(error,UpdateError)
        self.assertNotIn(SECRET,repr(error)+str(error.__cause__)+str(error.__context__))

class FeedTests(unittest.TestCase):
    def test_channel(self):
        self.assertEqual(choose([{"tagName":"v0.1.3-evaluation","isDraft":False,"isPrerelease":True},{"tagName":"v9.0.0-evaluation","isDraft":True,"isPrerelease":True},{"tagName":"v8.0.0","isDraft":False,"isPrerelease":True}],"0.1.1"),"v0.1.3-evaluation")
        self.assertIsNone(choose([]))
    def test_asset(self):
        raw=b"synthetic"; h=hashlib.sha256(raw).hexdigest()
        d={"tagName":"v0.1.3-evaluation","isDraft":False,"isPrerelease":True,"assets":[{"name":"SheetForge-Setup-0.1.3.exe","size":len(raw),"digest":"sha256:"+h}]}
        a=asset(d["tagName"],d,"0.1.1")
        with tempfile.TemporaryDirectory() as x:
            p=Path(x)/a.name;p.write_bytes(raw);verify_file(p,a)
            p.write_bytes(b"corrupted")
            with self.assertRaises(UpdateError):verify_file(p,a)
        d["assets"][0]["digest"]=None
        with self.assertRaises(UpdateError):asset(d["tagName"],d,"0.1.1")
    def test_activation(self):
        s={"Version":"0.1.1","PendingVersion":"0.1.2"}
        self.assertEqual(choose_activation(s,lambda v:True),{"Version":"0.1.2","PreviousVersion":"0.1.1","PendingVersion":""})
        with self.assertRaises(RuntimeError):choose_activation(s,lambda v:False)
        self.assertEqual(s["Version"],"0.1.1")
        with self.assertRaises(ValueError):choose_activation({"Version":"0.1.2","PendingVersion":"0.1.1"},lambda v:True)
        # Repair: the same version again keeps the fallback, and still has to start.
        same={"Version":"0.1.2","PreviousVersion":"0.1.1","PendingVersion":"0.1.2"}
        self.assertEqual(choose_activation(same,lambda v:True),{"Version":"0.1.2","PreviousVersion":"0.1.1","PendingVersion":""})
        with self.assertRaises(RuntimeError):choose_activation(same,lambda v:False)
        self.assertEqual(choose_activation({"Version":"0.1.2","PendingVersion":"0.1.2"},lambda v:True)["PreviousVersion"],"")
