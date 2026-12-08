import tempfile
import os
import unittest
from pathlib import Path
from sheet_forge.update import discover,version_tuple,_validate,UpdateError,high_water,AppMutex

class UpdateTests(unittest.TestCase):
    def test_local_newer_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name in ["SheetForge-Setup-0.0.9.exe","SheetForge-Setup-0.1.0.exe","SheetForge-Setup-0.1.2.exe","Other-9.0.0.exe"]:
                (p/name).write_bytes(b"synthetic fixture")
            self.assertEqual(discover(p,"0.1.0").name,"SheetForge-Setup-0.1.2.exe")
            self.assertIsNone(discover(p,"0.1.2"))
    def test_pin_product_version(self):
        p=Path("SheetForge-Setup-0.1.2.exe")
        pin="a"*64
        good=lambda _:dict(pin=pin,timestamped=True,product="Sheet Forge",version="0.1.2")
        _validate(p,pin,"0.1.0",good)
        _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,timestamped=True,product="Sheet Forge"+" "*49,version="0.1.2"))
        for product in [" Sheet Forge","Sheet Forge Other","Sheet Forge\t","Sheet Forge\u3000",None]:
            with self.assertRaises(UpdateError):
                _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,timestamped=True,product=product,version="0.1.2"))
        for bad in ["", "b"*64]:
            with self.assertRaises(UpdateError): _validate(p,bad,"0.1.0",good)
        with self.assertRaises(UpdateError): _validate(p,pin,"0.1.2",good)
        with self.assertRaises(UpdateError): _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,timestamped=True,product="Other",version="0.1.2"))
        with self.assertRaises(UpdateError): _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,timestamped=True,product="Sheet Forge",version="0.1.3"))
    def test_strict_version(self):
        for x in ["1.2","01.2.3","1.2.3-preview","1.2.3.4","-1.2.3","0.100.0","100.0.0","0.0.100"]:
            with self.assertRaises(UpdateError): version_tuple(x)
        self.assertEqual(version_tuple("1.2.3"),(1,2,3))

    def test_timestamp_required(self):
        p=Path("SheetForge-Setup-0.1.2.exe");pin="a"*64
        for flag in (None,False,0,"True"):
            with self.assertRaises(UpdateError):
                _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,product="Sheet Forge",version="0.1.2",timestamped=flag))
        _validate(p,pin,"0.1.0",lambda _:dict(pin=pin,product="Sheet Forge",version="0.1.2",timestamped=True))

    def test_high_water(self):
        self.assertEqual(high_water('0.1.1',102),'0.1.2')
        self.assertEqual(high_water('0.1.3',102),'0.1.3')
        self.assertEqual(high_water('0.1.3',-1),'0.1.3')

    @unittest.skipUnless(os.name=='nt','Windows mutex')
    def test_app_mutex_release(self):
        with AppMutex():
            with self.assertRaises(UpdateError):
                with AppMutex(): pass
        with AppMutex(): pass
