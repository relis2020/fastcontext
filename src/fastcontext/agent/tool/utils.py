import os
import platform
import shutil


def _find_existing_ag() -> str | None:
    ag_name = "ast-grep.exe" if platform.system() == "Windows" else "ast-grep"
    ag = shutil.which(ag_name)
    if ag and os.path.exists(ag):
        return ag
    return None


AG_PATH = _find_existing_ag()
