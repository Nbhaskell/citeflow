"""Run the API: python -m citeflow"""

import uvicorn

from citeflow.api.app import HOST, PORT, create_app
from citeflow.config import Settings


def main() -> None:
    uvicorn.run(create_app(Settings()), host=HOST, port=PORT)


if __name__ == "__main__":
    main()
