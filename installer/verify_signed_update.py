"""CI-only Authenticode test, ephemeral test key, never shipped."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from sheet_forge import update

def main():
    source=Path(sys.argv[1]).resolve()
    pin=os.environ["SHEET_FORGE_CI_TEST_PIN"]
    metadata=update._signature(source)
    print("Synthetic signed fixture metadata:", {"product":metadata.get("product"), "version":metadata.get("version"), "pin_matches":metadata.get("pin")==pin},flush=True)
    update._validate(source,pin,update.VERSION,lambda _:metadata)
    with tempfile.TemporaryDirectory() as tmp:
        inbox=Path(tmp)
        candidate=inbox/source.name
        candidate.write_bytes(source.read_bytes())
        with patch.object(update,"installed",return_value=True),patch.object(update,"inbox",return_value=inbox),patch.object(update,"TRUSTED_SIGNER_SHA256",pin):
            staged=update.stage(candidate)
            assert staged.read_bytes()==source.read_bytes()
            data=bytearray(candidate.read_bytes())
            data[1024]^=1
            candidate.write_bytes(data)
            try:update.stage(candidate)
            except Exception:pass
            else:raise RuntimeError("Tampered signed package was accepted")
        try:update._validate(source,"",update.VERSION,update._signature)
        except update.UpdateError:pass
        else:raise RuntimeError("Unconfigured production trust accepted")
    print("Authenticode pin, stage, tamper rejection and empty-pin fail closed PASS")

if __name__=="__main__":main()
