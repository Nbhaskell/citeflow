"""Run the API: python -m citeflow"""

import uvicorn

from citeflow.api.app import DEPLOYED_HOST, HOST, PORT, create_app
from citeflow.config import Settings


def main() -> None:
    settings = Settings()
    host = DEPLOYED_HOST if settings.deployed else HOST
    # X-Forwarded-For stays untrusted: a client could set it and pass the per-client login limit.
    uvicorn.run(create_app(settings), host=host, port=PORT)


if __name__ == "__main__":
    main()
