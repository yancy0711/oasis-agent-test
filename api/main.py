"""FastAPI routes for the OASIS parsing, HITL, run, and artifact services."""
from __future__ import annotations
import os
from typing import Literal
import httpx
import requests
from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response

from api.schemas import (ParseRequest, ParseResponse, PlaceConfirmRequest,
                         PlaceConfirmResponse, PlaceRequest, PlaceResolveResponse,
                         RunAccepted, RunRequest, RunRevisionRequest,
                         RunSnapshotResponse, UiConfigResponse, UploadResponse,
                         PlaceRouteRequest, PointRouteRequest, PointRouteResponse,
                         DataSourceStatusResponse)
from api.schemas import CoordinateOriginRequest, CoordinateOriginResponse, NamedOriginRequest
from api.schemas import OfficialResourcesResponse
from api.schemas import (LlmConnectionRequest, LlmConnectionResponse,
                         LlmModelsRequest, LlmModelsResponse, LlmSessionRevokeResponse)
from api.schemas import StreetViewResponse
from oasis.core.data.streetview import nearest_streetview
from oasis.services.application import OasisService
from oasis.core.cancellation import RunCancelled
from api.cancellation import call_while_connected


def create_app(service: OasisService | None = None) -> FastAPI:
    """Create an API application with an injectable service for offline tests."""
    app = FastAPI(title="OASIS Agent API", version="1.0.0")
    app.state.service = service or OasisService()
    router = APIRouter(prefix="/v1")

    @app.get("/health")
    async def health() -> dict:
        """Report process health without invoking external providers."""
        return {"status": "ok"}

    @router.get("/config", response_model=UiConfigResponse)
    def ui_config() -> dict:
        """Return presentation defaults and the browser-visible basemap key."""
        from oasis.core.data.thermal import utci_paths
        from oasis.core.data.era5_download import cds_configured

        cfg = app.state.service.cfg
        local_utci = bool(utci_paths(cfg))
        auto_utci = cds_configured()
        return {"optimization": cfg.get("optimization", {}),
                "accessibility": {key: value for key, value in cfg.get("accessibility", {}).items()
                                  if key not in {"ors_base_url"}},
                "agent": {"max_steps": cfg.get("llm", {}).get("max_agent_steps", 14),
                          "provider": cfg.get("llm", {}).get("provider", "openrouter"),
                          "model": cfg.get("llm", {}).get("model", ""),
                          "base_url": cfg.get("llm", {}).get("base_url", "")},
                "execution": {
                    "modes": ["auto", "quick", "precise"],
                    "default_mode": cfg.get("execution", {}).get("default_mode", "auto"),
                },
                "value_profiles": app.state.service.profiles,
                "carto_basemap_api_key": os.getenv("CARTO_BASEMAP_API_KEY", "").strip(),
                "sf_utci_configured": local_utci,
                "utci_configured": local_utci or auto_utci,
                "utci_auto_download": auto_utci}

    @router.get("/data-sources/status", response_model=DataSourceStatusResponse)
    def data_source_status(refresh: bool = False) -> dict:
        """Check approved providers and versions without replacing configured data."""
        return app.state.service.data_source_status(force=refresh)

    @router.get("/official-resources", response_model=OfficialResourcesResponse)
    def official_resources(place_name: str) -> dict:
        """Discover city/county official cooling-resource catalogs without replacing run data."""
        return app.state.service.official_resources(place_name)

    @app.get("/streetview", response_model=StreetViewResponse)
    def streetview(lat: float, lon: float, radius_m: int | None = None) -> dict:
        """Return the nearest Mapillary image while keeping its access token server-side."""
        configured_radius = app.state.service.cfg.get("data", {}).get("streetview", {}).get("radius_m", 100)
        try:
            return nearest_streetview(lat, lon, int(radius_m or configured_radius))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/llm/test", response_model=LlmConnectionResponse)
    def test_llm_connection(request: Request, settings: LlmConnectionRequest) -> dict:
        """Test one BYOK connection and return only an opaque in-memory session ID."""
        host = request.client.host if request.client else ""
        allow_private = host in {"127.0.0.1", "::1", "localhost", "testclient"}
        try:
            return app.state.service.test_llm_connection(
                settings.provider, settings.base_url, settings.model,
                settings.api_key.get_secret_value(), allow_private=allow_private,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @router.post("/llm/models", response_model=LlmModelsResponse)
    def list_llm_models(request: Request, settings: LlmModelsRequest) -> dict:
        """Discover endpoint models; credentials are used for this request only."""
        host = request.client.host if request.client else ""
        allow_private = host in {"127.0.0.1", "::1", "localhost", "testclient"}
        try:
            return app.state.service.list_llm_models(
                settings.provider, settings.base_url, settings.api_key.get_secret_value(),
                allow_private=allow_private,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @router.delete("/llm/sessions/{session_id}", response_model=LlmSessionRevokeResponse)
    def revoke_llm_session(session_id: str) -> dict:
        """Clear a visitor-supplied credential when its browser session ends."""
        return {"revoked": app.state.service.revoke_llm_session(session_id)}

    @router.post("/parse", response_model=ParseResponse)
    def parse(request: ParseRequest) -> dict:
        """Parse one natural-language task draft."""
        try: return app.state.service.parse(request.prompt, request.llm_session_id)
        except KeyError as exc: raise HTTPException(401, str(exc)) from exc
        except Exception as exc: raise HTTPException(422, str(exc)) from exc

    @router.post("/places/resolve", response_model=PlaceResolveResponse)
    def resolve_place(request: PlaceRequest) -> dict:
        """Resolve a study area into compact candidate metadata."""
        try: return app.state.service.resolve_place(request.place_name)
        except Exception as exc: raise HTTPException(422, str(exc)) from exc

    @router.post("/places/confirm", response_model=PlaceConfirmResponse)
    def confirm_place(request: PlaceConfirmRequest) -> dict:
        """Confirm one candidate from a prior resolution."""
        try: return app.state.service.confirm_place(request.resolution_id, request.candidate_id)
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc

    @router.post("/places/reverse-origin", response_model=CoordinateOriginResponse)
    def reverse_route_origin(request: CoordinateOriginRequest) -> dict:
        """Resolve a browser coordinate into supported US city or county choices."""
        try:
            return app.state.service.reverse_route_origin(
                request.longitude, request.latitude
            )
        except Exception as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/places/search-origin", response_model=CoordinateOriginResponse)
    def search_route_origin(request: NamedOriginRequest) -> dict:
        """Search a named point while preserving the already parsed route task."""
        try: return app.state.service.search_route_origin(request.query)
        except Exception as exc: raise HTTPException(422, str(exc)) from exc

    @router.post("/uploads", response_model=UploadResponse)
    async def upload_candidates(file: UploadFile = File(...),
                                coordinate_system: Literal["epsg", "gcj02"] = Form("epsg"),
                                epsg: int = Form(4326, gt=0)) -> dict:
        """Upload one candidate CSV into backend-managed storage."""
        try:
            return await run_in_threadpool(app.state.service.upload_candidates, file.filename or "candidates.csv",
                                           await file.read(), coordinate_system, epsg)
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc

    @router.get("/regional-data")
    def regional_data(place_name: str) -> dict:
        try:
            return app.state.service.regional_data(place_name)
        except (requests.RequestException, OSError, ValueError) as exc:
            raise HTTPException(422, f"Could not load regional demand data. {exc}") from exc

    @router.get("/regional-data/download")
    def download_regional_data(place_name: str, layer: Literal["demand", "boundary"] = "demand") -> Response:
        try:
            body = app.state.service.regional_demand_geojson(place_name, layer)
        except (requests.RequestException, OSError, ValueError) as exc:
            raise HTTPException(422, f"Could not load the regional {layer} layer. {exc}") from exc
        return Response(body, media_type="application/geo+json",
                        headers={"Content-Disposition": f'attachment; filename="regional-{layer}.geojson"'})

    @router.post("/uploads/demand/shapefile")
    async def read_demand_shapefile(files: list[UploadFile] = File(...)) -> dict:
        from oasis.core.data.shapefile_upload import shapefile_geojson

        if len(files) > 5:
            raise HTTPException(422, "Choose one Shapefile ZIP or up to five matching components.")
        parts = []
        limit = 20 * 1024 * 1024
        for file in files:
            content = await file.read(limit + 1)
            limit -= len(content)
            if limit < 0:
                raise HTTPException(413, "Demand files must total 20 MiB or less.")
            parts.append((file.filename or "", content))
        try:
            return await run_in_threadpool(shapefile_geojson, parts)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/uploads/demand/preview")
    async def preview_demand(
        file: UploadFile = File(...), epsg: int = Form(4326, gt=0),
        coordinate_system: Literal["epsg", "gcj02"] = Form("epsg"),
    ) -> dict:
        from oasis.core.data.regional import reproject_demand_preview

        content = await file.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(413, "Demand GeoJSON must be 20 MiB or smaller.")
        try:
            return await run_in_threadpool(reproject_demand_preview, content, epsg, coordinate_system)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/uploads/demand")
    async def upload_demand(
        file: UploadFile = File(...), place_name: str = Form(..., max_length=250),
        id_field: str = Form(...), population_field: str = Form(...),
        older_field: str = Form(""), epsg: int = Form(4326, gt=0),
        year: int | None = Form(None, ge=1900, le=2100),
        coordinate_system: Literal["epsg", "gcj02"] = Form("epsg"),
    ) -> dict:
        content = await file.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(413, "Demand GeoJSON must be 20 MiB or smaller.")
        try:
            return await run_in_threadpool(
                app.state.service.upload_demand, file.filename or "", content, place_name,
                {"id": id_field, "population": population_field, "older": older_field}, epsg, year, coordinate_system,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post("/runs", response_model=RunAccepted, response_model_exclude_none=True,
                 status_code=status.HTTP_202_ACCEPTED)
    def start_run(request: RunRequest) -> dict:
        """Queue one confirmed task for bounded background execution."""
        try: return app.state.service.start_run(
            request.task, request.mode, request.candidate_upload_id,
            llm_session_id=request.llm_session_id,
        )
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc

    @router.get("/runs/{run_id}", response_model=RunSnapshotResponse)
    def get_run(run_id: str) -> dict:
        """Return current status, progress, events, and any terminal result."""
        try: return app.state.service.run_snapshot(run_id)
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc

    @router.post("/runs/{run_id}/cancel", response_model=RunSnapshotResponse,
                 status_code=status.HTTP_202_ACCEPTED)
    def cancel_run(run_id: str) -> dict:
        """Terminate the isolated run process while retaining committed caches."""
        try: return app.state.service.cancel_run(run_id)
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc

    @router.post("/runs/{run_id}/revisions", response_model=RunAccepted,
                 response_model_exclude_none=True, status_code=status.HTTP_202_ACCEPTED)
    def revise_run(run_id: str, request: RunRevisionRequest) -> dict:
        """Create an immutable child run from revised confirmed parameters."""
        try:
            return app.state.service.revise_run(
                run_id, request.task, request.mode, request.candidate_upload_id,
                llm_session_id=request.llm_session_id,
            )
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc

    @router.post("/runs/{run_id}/routes", response_model=PointRouteResponse)
    async def plan_point_route(run_id: str, request: PointRouteRequest, connection: Request) -> dict:
        """Plan a route from a user-selected point to the network-nearest selected candidate facility."""
        try:
            return await call_while_connected(
                connection, app.state.service.plan_point_route,
                run_id, request.longitude, request.latitude, request.mode,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RunCancelled as exc:
            raise HTTPException(409, "Route request cancelled.") from exc
        except (RuntimeError, httpx.HTTPError) as exc:
            raise HTTPException(503, str(exc)) from exc

    @router.post("/runs/{run_id}/routes/from-place", response_model=PointRouteResponse)
    async def plan_place_route(run_id: str, request: PlaceRouteRequest, connection: Request) -> dict:
        """Geocode an origin within the study area, then plan to the network-nearest site."""
        try:
            return await call_while_connected(
                connection, app.state.service.plan_place_route, run_id, request.query, request.mode,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RunCancelled as exc:
            raise HTTPException(409, "Route request cancelled.") from exc
        except (RuntimeError, httpx.HTTPError) as exc:
            raise HTTPException(503, str(exc)) from exc

    @router.get("/runs/{run_id}/input-layers")
    def run_input_layers(run_id: str, request: Request) -> Response:
        try:
            etag, payload = app.state.service.input_layers(run_id, request.headers.get("if-none-match"))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
        if payload is None:
            return Response(status_code=304, headers=headers)
        return JSONResponse(payload, headers=headers)

    @router.get("/runs/{run_id}/artifacts/{name}")
    def get_artifact(run_id: str, name: str) -> FileResponse:
        """Serve one allow-listed artifact; caller paths are never accepted."""
        try: path = app.state.service.artifact(run_id, name)
        except KeyError as exc: raise HTTPException(404, str(exc)) from exc
        media = {".geojson": "application/geo+json", ".png": "image/png", ".md": "text/markdown"}.get(path.suffix.lower())
        return FileResponse(
            path, media_type=media, filename=path.name,
            content_disposition_type="inline",
        )

    app.include_router(router)
    from api.resident import create_resident_router
    app.include_router(create_resident_router(app.state.service))
    return app


app = create_app()
