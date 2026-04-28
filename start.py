"""
start.py — One-command launcher for the full Reddit Graph AI platform.

Usage:
  python start.py                          # Start both servers (ports 8000 + 8050)
  python start.py --ngrok --token <TOKEN>  # Also open an ngrok tunnel to the API
  python start.py --ngrok-dash --token <TOKEN> # Tunnel to the Dash UI instead

The FastAPI backend starts on  http://localhost:8000
The Dash frontend starts on    http://localhost:8050
Interactive API docs:          http://localhost:8000/docs
"""

import argparse, subprocess, sys, time, os, threading, signal

PYTHON = sys.executable
BASE   = os.path.dirname(os.path.abspath(__file__))


def start_backend(port: int = 8000, ngrok: bool = False, token: str = ""):
    cmd = [PYTHON, "backend.py", "--port", str(port)]
    if ngrok:
        cmd.append("--ngrok")
    if token:
        cmd += ["--token", token]
    return subprocess.Popen(cmd, cwd=BASE)


def start_frontend(api_base: str = "http://localhost:8000"):
    env = os.environ.copy()
    env["API_BASE"] = api_base
    return subprocess.Popen([PYTHON, "app.py"], cwd=BASE, env=env)


def wait_for_backend(port: int = 8000, timeout: int = 30):
    import urllib.request
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://localhost:{port}/health", timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    p = argparse.ArgumentParser(description="Reddit Graph AI — Platform Launcher")
    p.add_argument("--api-port",    type=int,  default=8000)
    p.add_argument("--dash-port",   type=int,  default=8050)
    p.add_argument("--ngrok",       action="store_true",
                   help="Open an ngrok tunnel to the FastAPI backend")
    p.add_argument("--ngrok-dash",  action="store_true",
                   help="Open an ngrok tunnel to the Dash frontend")
    p.add_argument("--token",       type=str, default="",
                   help="ngrok auth token (paste from dashboard.ngrok.com)")
    args = p.parse_args()

    procs = []

    # ── 1. Start FastAPI backend ──────────────────────────────────────────
    print(f"\n[1/2] Starting FastAPI backend on port {args.api_port}...")
    backend_proc = start_backend(args.api_port, ngrok=args.ngrok, token=args.token)
    procs.append(backend_proc)

    # Wait up to 15s for backend to be ready
    ready = wait_for_backend(args.api_port, timeout=15)
    if ready:
        print(f"      FastAPI ready -> http://localhost:{args.api_port}")
        print(f"      Swagger docs  -> http://localhost:{args.api_port}/docs")
    else:
        print("      WARNING: Backend did not respond in time. Continuing anyway...")

    # ── 2. Open ngrok tunnel to Dash (optional) ───────────────────────────
    ngrok_dash_url = None
    if args.ngrok_dash:
        try:
            from pyngrok import ngrok, conf
            if args.token:
                conf.get_default().auth_token = args.token
            tunnel = ngrok.connect(args.dash_port, bind_tls=True)
            ngrok_dash_url = tunnel.public_url
            print(f"\n      ngrok Dash URL -> {ngrok_dash_url}")
        except Exception as e:
            print(f"      ngrok-dash failed: {e}")

    # ── 3. Start Dash frontend ────────────────────────────────────────────
    api_base = f"http://localhost:{args.api_port}"
    print(f"\n[2/2] Starting Dash frontend on port {args.dash_port}...")
    dash_proc = start_frontend(api_base=api_base)
    procs.append(dash_proc)

    time.sleep(2)
    print(f"\n{'='*55}")
    print(f"  Reddit Community Intelligence System")
    print(f"{'='*55}")
    print(f"  Dash UI   -> http://localhost:{args.dash_port}")
    print(f"  API       -> http://localhost:{args.api_port}")
    print(f"  API Docs  -> http://localhost:{args.api_port}/docs")
    if ngrok_dash_url:
        print(f"  ngrok URL -> {ngrok_dash_url}")
    print(f"{'='*55}")
    print("  Press Ctrl+C to stop both servers.\n")

    # ── Wait for Ctrl+C ───────────────────────────────────────────────────
    try:
        while True:
            # Restart any process that crashed
            for proc in procs:
                if proc.poll() is not None:
                    print(f"  [!] A process exited (code {proc.returncode}). Stopping all.")
                    for p in procs:
                        p.terminate()
                    sys.exit(1)
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  Shutting down...")
        for proc in procs:
            proc.terminate()
        print("  Done.")


if __name__ == "__main__":
    main()
