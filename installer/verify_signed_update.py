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
    assert metadata.get("timestamped") is False
    try:update._validate(source,pin,update.VERSION,lambda _:metadata)
    except update.UpdateError as exc:
        assert str(exc)=="Trusted timestamp required"
    else:raise RuntimeError("Timestamp-free fixture accepted by production gate")
    update._validate(source,pin,update.VERSION,lambda _:metadata,require_timestamp=False)
    with tempfile.TemporaryDirectory() as tmp:
        inbox=Path(tmp)
        candidate=inbox/source.name
        candidate.write_bytes(source.read_bytes())
        with patch.object(update,"installed",return_value=True),patch.object(update,"inbox",return_value=inbox),patch.object(update,"TRUSTED_SIGNER_SHA256",pin):
            # The production entry point must refuse the actual CI-only signature.
            try:update.stage(candidate)
            except update.UpdateError as exc:
                assert str(exc)=="Trusted timestamp required"
            else:raise RuntimeError("Production stage accepted timestamp-free fixture")
            staged=update._stage(candidate,update._signature,require_timestamp=False)
            assert staged.read_bytes()==source.read_bytes()
            data=bytearray(candidate.read_bytes())
            data[1024]^=1
            candidate.write_bytes(data)
            try:update._stage(candidate,update._signature,require_timestamp=False)
            except Exception:pass
            else:raise RuntimeError("Tampered signed package was accepted")
        try:update._validate(source,"",update.VERSION,update._signature)
        except update.UpdateError:pass
        else:raise RuntimeError("Unconfigured production trust accepted")
    print("Authenticode pin, stage, tamper rejection and empty-pin fail closed PASS")

if __name__=="__main__":main()
