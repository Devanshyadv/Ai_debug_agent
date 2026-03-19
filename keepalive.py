"""
Run this locally to keep your Railway deployment awake during demos.
Usage: python keepalive.py https://your-app.up.railway.app
"""
import sys
import time
import urllib.request


def keep_alive(url: str, interval: int = 25 * 60) -> None:
    health_url = f"{url.rstrip('/')}/health"
    print(f"Keeping {health_url} awake. Ping every {interval // 60} min. Ctrl+C to stop.")
    while True:
        try:
            with urllib.request.urlopen(health_url, timeout=10) as r:
                print(f"[{time.strftime('%H:%M:%S')}] Ping OK — {r.status}")
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] Ping failed: {e}")
        time.sleep(interval)


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else input("Railway URL: ")
    keep_alive(url)
