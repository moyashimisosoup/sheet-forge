import hashlib
import tempfile
import unittest
from pathlib import Path
from sheet_forge.private_feed import choose,asset,verify_file
from sheet_forge.update import UpdateError
from sheet_forge.launcher import choose_activation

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
