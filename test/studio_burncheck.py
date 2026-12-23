"""Runs the Studio design's burn-in checker (burncheck.py, kept with the design, not in this repository) against Maré's
REAL Studio: the mock on its own port serves /__studio-burn (Maré + test/studio_burn.js, which signs in, plays and opens
Studio by itself). burncheck.py launches Chromium without a click, so this wrapper lets sound start without one
(--autoplay-policy=no-user-gesture-required) and otherwise runs burncheck.py unchanged.

  python3 test/studio_burncheck.py [--burncheck PATH] [burncheck.py options…]
  e.g. python3 test/studio_burncheck.py --speed 10 --sim-min 60 --scenario evening --out test-output/burn

PATH defaults to $BURNCHECK, else the judge's copy beside the design. Exit code = burncheck.py's (0 = every rule passes).
"""
import os, runpy, subprocess, sys, time
from urllib.request import urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = '/tmp/claude-0/-home-user-Mar-/feb3dcbc-beba-5b7c-86bd-32995db823ca/scratchpad/judge/burn/burncheck.py'
PORT = int(os.environ.get('MARE_MOCK_PORT', '8852'))


def main():
    args = sys.argv[1:]
    bc = os.environ.get('BURNCHECK', DEFAULT)
    if '--burncheck' in args:
        i = args.index('--burncheck'); bc = args[i + 1]; del args[i:i + 2]
    if not os.path.isfile(bc): sys.exit(f'burncheck.py not found: {bc} (give --burncheck PATH)')
    url = f'http://127.0.0.1:{PORT}/__studio-burn'
    mock = subprocess.Popen([sys.executable, os.path.join(HERE, 'mock_server.py'), os.path.join(HERE, '..', 'app')],
                            env=dict(os.environ, MARE_MOCK_PORT=str(PORT)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: urlopen(url, timeout=1).read(); break
            except Exception: time.sleep(0.2)
        import playwright.sync_api as sa
        orig = sa.sync_playwright

        class WithSound:
            def __init__(self): self.cm = orig()
            def __enter__(self):
                p = self.cm.__enter__(); launch = p.chromium.launch
                def launch2(**kw):
                    kw['args'] = list(kw.get('args') or []) + ['--autoplay-policy=no-user-gesture-required']
                    return launch(**kw)
                p.chromium.launch = launch2
                return p
            def __exit__(self, *a): return self.cm.__exit__(*a)
        sa.sync_playwright = WithSound   # burncheck.py imports it inside capture(), after this
        sys.argv = [bc, url] + args
        sys.path.insert(0, os.path.dirname(bc))
        try: runpy.run_path(bc, run_name='__main__')
        except SystemExit as e: return e.code or 0
        return 0
    finally:
        mock.terminate()


if __name__ == '__main__':
    sys.exit(main())
