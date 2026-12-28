"""Fake plugin fixture for EXT-150-B: never reads stdin; starts a grandchild and reports its pid on stderr."""
import subprocess
import sys
import time


def main():
    child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.stderr.write("grandchild pid=%d\n" % child.pid)
    sys.stderr.flush()
    time.sleep(60)


if __name__ == "__main__":
    main()
