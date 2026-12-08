"""HTTP API (docs/TRD.md section 8). Phase 0 has only the status route."""

from fastapi import FastAPI
from pydantic import BaseModel

from citeflow import __version__
from citeflow.config import Settings

# No login exists until Phase 6, so the API listens on this machine only.
HOST = "127.0.0.1"
PORT = 8400


class Status(BaseModel):
    """What the service can say about itself. `None` means not reported yet: that part is
    built in a later phase, so it is not claimed to be working."""

    service: str
    version: str
    provider: str
    model: str | None
    allow_hosted: bool
    synthetic_data: bool
    model_reachable: bool | None
    database: str | None
    mcp_server: str | None
    spend_usd_today: str | None


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="CiteFlow API", version=__version__)

    @app.get("/api/status")
    def status() -> Status:
        return Status(
            service="citeflow",
            version=__version__,
            provider=settings.provider,
            model=settings.model,
            allow_hosted=settings.allow_hosted,
            synthetic_data=True,
            model_reachable=None,
            database=None,
            mcp_server=None,
            spend_usd_today=None,
        )

    return app
