import sys
from sheet_forge.gui import main

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        from sheet_forge.smoke import run
        run()
    else:
        main()
