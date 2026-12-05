import uvicorn

from .config import load_settings

if __name__ == "__main__":
    s = load_settings()
    print(f"Break the Bot → http://{s.host}:{s.port}  (provider: {s.provider})")
    # One worker: live attempts and rate limiters are in memory. proxy_headers=False so the
    # app alone decides whether to trust X-Forwarded-For (BTB_TRUST_PROXY). Access logs are
    # off by default because they contain client IPs (BTB_ACCESS_LOG=1 turns them on).
    uvicorn.run("app.main:create_app", factory=True, host=s.host, port=s.port, workers=1,
                proxy_headers=False, server_header=False, access_log=s.access_log)
