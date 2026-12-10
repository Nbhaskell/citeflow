"""Run the API: python -m citeflow"""

import uvicorn

from citeflow.api.app import DEPLOYED_HOST, HOST, PORT, create_app
from citeflow.config import Settings


def main() -> None:
    settings = Settings()
    host = DEPLOYED_HOST if settings.deployed else HOST
    # The host's proxy ends HTTPS; trust its X-Forwarded-* headers only when deployed.
    uvicorn.run(
        create_app(settings),
        host=host,
        port=PORT,
        proxy_headers=settings.deployed,
        forwarded_allow_ips="*" if settings.deployed else None,
    )


if __name__ == "__main__":
    main()
