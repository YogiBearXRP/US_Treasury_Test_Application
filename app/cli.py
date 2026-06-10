"""Console entry point: `ttb-verifier` (installed via `pip install -e .`).

Thin wrapper around uvicorn so reviewers can launch the API with one command.
Honors PORT and all the env vars documented in .env.example / README.
"""
import os


def main() -> None:
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
        reload=os.environ.get("RELOAD", "").lower() in ("1", "true", "yes"),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
