#!/usr/bin/env python3
"""
Load generator: sends micro-batches of JSON log events to POST /ingest.
Configurable: rate, duration, IPs, and optional burst of failed logins from one IP.
"""
import argparse
import random
import time
import urllib.request
import json
from datetime import datetime, timezone
from typing import List, Dict, Any


def utc_ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_event(ip: str, action: str, status_code: int, endpoint: str, source: str = "generator", user_id: str | None = None) -> Dict[str, Any]:
    return {
        "ts": utc_ts(),
        "ip": ip,
        "action": action,
        "status_code": status_code,
        "endpoint": endpoint,
        "source": source,
        "user_id": user_id,
    }


def random_event(ips: List[str], endpoints: List[str], actions: List[tuple]) -> Dict[str, Any]:
    ip = random.choice(ips)
    action, status = random.choice(actions)
    endpoint = random.choice(endpoints)
    return make_event(ip, action, status, endpoint, user_id=f"user_{random.randint(1, 50)}")


def main():
    ap = argparse.ArgumentParser(description="Send log events to /ingest in micro-batches")
    ap.add_argument("--url", default="http://localhost:8000/ingest", help="POST /ingest URL")
    ap.add_argument("--rate", type=float, default=1.0, help="Batches per second")
    ap.add_argument("--batch-size", type=int, default=5, help="Events per batch")
    ap.add_argument("--duration", type=int, default=60, help="Run for N seconds (0 = forever until Ctrl+C)")
    ap.add_argument("--ips", type=int, default=10, help="Number of distinct IPs (10.0.0.1 ...)")
    ap.add_argument("--burst-ip", type=str, default=None, help="If set, add a burst of failed logins from this IP each batch")
    ap.add_argument("--burst-per-batch", type=int, default=15, help="Failed login events per batch for burst IP")
    args = ap.parse_args()

    base_url = args.url.rstrip("/").replace("/ingest", "")
    ingest_url = base_url + "/ingest"

    ips = [f"10.0.0.{i}" for i in range(1, args.ips + 1)]
    endpoints = ["/api/login", "/api/logout", "/api/read", "/api/write", "/health"]
    actions = [
        ("login", 200),
        ("login", 401),
        ("login", 403),
        ("auth_fail", 401),
        ("logout", 200),
        ("read", 200),
        ("write", 201),
    ]

    interval = 1.0 / args.rate if args.rate > 0 else 1.0
    batch_num = 0
    start = time.monotonic()

    try:
        while True:
            batch: List[Dict[str, Any]] = []
            for _ in range(args.batch_size):
                batch.append(random_event(ips, endpoints, actions))
            if args.burst_ip:
                for _ in range(args.burst_per_batch):
                    batch.append(make_event(args.burst_ip, "login", 401, "/api/login", user_id="burst_user"))
                    batch.append(make_event(args.burst_ip, "auth_fail", 401, "/api/login"))

            data = json.dumps(batch).encode("utf-8")
            req = urllib.request.Request(ingest_url, data=data, method="POST", headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    out = json.loads(r.read().decode())
                    print(f"batch {batch_num}: received={out.get('received')} inserted={out.get('inserted')} deduped={out.get('deduped')} rejected={out.get('rejected')}")
            except Exception as e:
                print(f"batch {batch_num}: error {e}")

            batch_num += 1
            if args.duration > 0 and (time.monotonic() - start) >= args.duration:
                print("Duration reached, exiting.")
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        print("Stopped by user.")


if __name__ == "__main__":
    main()
