import sys
from sheet_forge.dpi import configure_dpi
configure_dpi()
from sheet_forge.gui import main
from sheet_forge.version import VERSION

if __name__ == "__main__":
    if sys.argv[1:]==["--self-test"]:
        from sheet_forge.smoke import run
        run()
    elif sys.argv[1:]==["--self-test","packaged"]:
        from sheet_forge.package import packaged
        if not packaged(): raise SystemExit(3)
        from sheet_forge.smoke import run
        run()
    elif len(sys.argv)==3 and sys.argv[1]=="--startup-probe":
        if sys.argv[2]!=VERSION: raise SystemExit(2)
        from sheet_forge.smoke import run
        run()
    elif len(sys.argv)==3 and sys.argv[1]=="--ready-event":
        main(sys.argv[2])
    elif len(sys.argv)==1:
        main()
    else:
        raise SystemExit(2)
