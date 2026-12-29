VERSION = "0.1.22"
CHANNEL = "evaluation"
# Leaving the evaluation channel is the owner's decision: it drops the "invented tables only" notice.
EVALUATION = CHANNEL == "evaluation"
SUFFIX = "（評価版）" if EVALUATION else ""
# Production signing owner must review and commit the SHA-256 certificate pin.
# Empty means no update may be executed, including unsigned evaluation builds.
TRUSTED_SIGNER_SHA256 = ""
