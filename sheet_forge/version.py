# The name users see. The repository, the program file and the saved JSON keep the internal name "Sheet Forge".
NAME = "Dummy Table Maker"
VERSION = "1.0.0"
# "stable" is for the Microsoft Store only: it drops the "invented tables only" notice and every update path of the app itself.
# The owner decided on it on 2027-01-01. An evaluation Setup can be built only with "evaluation".
CHANNEL = "stable"
EVALUATION = CHANNEL == "evaluation"
SUFFIX = "（評価版）" if EVALUATION else ""
# Production signing owner must review and commit the SHA-256 certificate pin.
# Empty means no update may be executed, including unsigned evaluation builds.
TRUSTED_SIGNER_SHA256 = ""
