# -*- coding: utf-8 -*-
"""Auction Shadow Mode Launcher — double-click or CLI start.

Checks QMT, creates dirs, launches shadow_runner as subprocess.
Colored terminal output: SIGNAL=yellow, RISK=red, REPORT=cyan.
Ctrl+C → graceful terminate.
Python 3.6 compatible.
"""
import sys, os, time, subprocess, signal

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)

# ── Color codes (Windows 10+ ANSI) ──
YELLOW = '\033[93m'
RED = '\033[91m'
CYAN = '\033[96m'
GREEN = '\033[92m'
RESET = '\033[0m'
BOLD = '\033[1m'


def check_qmt():
    """Check if XtMiniQmt.exe is running."""
    try:
        output = os.popen('tasklist /FI "IMAGENAME eq XtMiniQmt.exe" 2>NUL').read()
        if 'XtMiniQmt.exe' in output:
            print(GREEN + '[OK] QMT (XtMiniQmt.exe) is running' + RESET)
            return True
        print(RED + '[WARN] QMT NOT running — auction data may be unavailable' + RESET)
        return False
    except Exception:
        return False


def setup_dirs():
    """Ensure log and report directories exist."""
    for d in ['logs', 'reports']:
        path = os.path.join(PROJECT_ROOT, d)
        os.makedirs(path, exist_ok=True)
    print(GREEN + '[OK] Directories: logs/ reports/' + RESET)


def check_files():
    """Verify all required files exist."""
    required = [
        'src/simulation/auction_shadow_runner.py',
        'src/simulation/auction_scheduler.py',
        'src/strategies/auction_one_two.py',
        'src/engines/auction_factor_engine.py',
        'src/engines/lhj_valuation_engine.py',
        'src/risk_control/auction_risk_manager.py',
    ]
    missing = []
    for f in required:
        if not os.path.exists(os.path.join(PROJECT_ROOT, f)):
            missing.append(f)
    if missing:
        print(RED + '[MISSING] {} files:'.format(len(missing)) + RESET)
        for f in missing:
            print('  - {}'.format(f))
        return False
    print(GREEN + '[OK] All {} required files present'.format(len(required)) + RESET)
    return True


def colorize_line(line):
    """Apply color based on keyword."""
    if 'SIGNAL' in line or 'signal' in line.lower():
        return YELLOW + line + RESET
    elif 'RISK' in line or 'STOP' in line or 'stop' in line.lower():
        return RED + line + RESET
    elif 'REPORT' in line or 'Daily' in line or '日报' in line:
        return CYAN + line + RESET
    return line


def main():
    print(BOLD + '=' * 55 + RESET)
    print(BOLD + '  Auction Shadow Mode Launcher' + RESET)
    print(BOLD + '  Project: ' + PROJECT_ROOT + RESET)
    print(BOLD + '=' * 55 + RESET)
    print()

    # Pre-flight
    check_qmt()
    setup_dirs()
    if not check_files():
        print(RED + '[ABORT] Missing files — cannot start.' + RESET)
        return 1
    print()

    # Launch shadow runner as subprocess
    runner_path = os.path.join(PROJECT_ROOT, 'src', 'simulation', 'auction_shadow_runner.py')
    print(GREEN + '[START] Launching auction shadow runner...' + RESET)
    print(CYAN + '  Log: logs/auction_shadow_{}.log'.format(
        __import__('datetime').datetime.now().strftime('%Y%m%d')) + RESET)
    print(CYAN + '  Report: reports/auction_shadow_{}.json'.format(
        __import__('datetime').datetime.now().strftime('%Y%m%d')) + RESET)
    print('  Press Ctrl+C to stop')
    print('-' * 55)

    proc = None
    try:
        proc = subprocess.Popen(
            [sys.executable, '-u', runner_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=PROJECT_ROOT,
            bufsize=1,
        )

        # Real-time output with coloring
        if proc.stdout:
            for raw_line in iter(proc.stdout.readline, b''):
                line = raw_line.decode('utf-8', errors='replace').rstrip()
                print(colorize_line(line), flush=True)

        proc.wait()
        print()
        print(GREEN + '[DONE] Shadow runner exited normally.' + RESET)

    except KeyboardInterrupt:
        print()
        print(YELLOW + '[STOP] Ctrl+C received — shutting down gracefully...' + RESET)
        if proc and proc.poll() is None:
            proc.terminate()
            time.sleep(1)
            if proc.poll() is None:
                proc.kill()
        print(GREEN + '[DONE] Shadow runner stopped.' + RESET)

    return 0


if __name__ == '__main__':
    sys.exit(main())
