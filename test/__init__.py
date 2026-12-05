import os
import pwd

run = os.environ.get("BRAID_TEST_RUN", "")
owned = ("HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")
if not run or any(not os.environ.get(k, "").startswith(run + "/") for k in owned):
    raise RuntimeError("run the tests with ./test.sh, which gives them a HOME, XDG_* and TMPDIR of their own")
if os.path.realpath(os.environ["HOME"]) == os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir):
    raise RuntimeError("HOME is the real home")
