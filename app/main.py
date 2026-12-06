import hashlib
import json
import logging
import os
import secrets
from base64 import b64encode
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.security import (
    get_current_user_id,
    rate_limiter,
    require_admin_or_ingest_service,
    verify_csrf,
)
from app.database import check_db_health, check_vector_health, engine, get_db
from app.models.campaign import Campaign, MatchResult, MatchRun
from app.models.influencer import Influencer
from app.routers import auth, shortlists
from app.schemas.campaign import (
    AnalyzeBriefRequest,
    AnalyzeBriefResponse,
    CampaignCreate,
    CampaignGenerateRequest,
    CampaignListResponse,
    CampaignResponse,
    CampaignUpdate,
    InfluencerListResponse,
    InfluencerResponse,
    IngestRequest,
    MatchRunRequest,
    MatchRunResponse,
)
from app.services.data_scraper.scraper import IngestionScraperEngine
from app.services.llm import analyze_brief_intent, extract_campaign_parameters
from app.services.matching import MatchingOrchestrator


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def _configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        if settings.is_production:
            handler.setFormatter(_JsonLogFormatter())
        else:
            handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(handler)


_configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_startup()
    logger.info("MatchInfluence API starting in '%s' mode.", settings.ENVIRONMENT)
    yield
    await engine.dispose()
    logger.info("MatchInfluence API shut down cleanly.")


app = FastAPI(
    title="MatchInfluence API",
    description="Enterprise Influencer Matching & Scoring Engine",
    version="3.1.0",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Internal-API-Key"],
)


@app.middleware("http")
async def request_size_limit_middleware(request: Request, call_next):
    max_bytes = settings.MAX_REQUEST_BODY_BYTES
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={"detail": "Request payload exceeds maximum allowed size."},
                )
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Invalid Content-Length header."},
            )

    # CP4-02: Also enforce actual streamed body size (handles chunked transfer encoding without Content-Length)
    if request.method in {"POST", "PUT", "PATCH"}:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > max_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    content={"detail": "Request payload exceeds maximum allowed size."},
                )
        body_bytes = bytes(body)

        async def _replay_receive():
            return {"type": "http.request", "body": body_bytes, "more_body": False}

        request._receive = _replay_receive  # type: ignore[attr-defined]
        request._body = body_bytes  # type: ignore[attr-defined]

    return await call_next(request)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def staging_access_middleware(request: Request, call_next):
    if settings.ENVIRONMENT != "staging" or request.url.path in {"/health/live", "/health/ready"}:
        return await call_next(request)

    authorization = request.headers.get("authorization", "").encode("latin-1")
    expected = b"Basic " + b64encode(f"staging:{settings.STAGING_ACCESS_TOKEN}".encode())
    if not settings.STAGING_ACCESS_TOKEN or not secrets.compare_digest(authorization, expected):
        return JSONResponse(
            {"detail": "Staging access required."},
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="MatchInfluence staging"', "Cache-Control": "no-store"},
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


app.include_router(auth.router)
app.include_router(shortlists.router)


# ==========================================
# Health & Readiness Probes
# ==========================================

@app.get("/health/live", tags=["Health"])
async def health_live():
    if settings.ENVIRONMENT == "staging":
        return {"status": "live"}
    return {"status": "live", "version": "3.1.0"}


@app.get("/health/ready", tags=["Health"])
async def health_ready():
    from app.services.ai import get_embedding_runtime_info

    db_ok, db_msg = await check_db_health()
    vec_ok, vec_msg = await check_vector_health()
    ready = db_ok and vec_ok
    deps = {
        "postgres": db_msg,
        "vector_store": vec_msg,
    }
    if settings.VECTOR_BACKEND == "chroma":
        deps["chromadb"] = vec_msg
    else:
        deps["pgvector"] = vec_msg
    payload = {
        "status": "ready" if ready else "degraded",
        "vector_backend": settings.VECTOR_BACKEND,
        "embedding_runtime": get_embedding_runtime_info(),
        "dependencies": deps,
    }
    if settings.ENVIRONMENT == "staging":
        payload = {"status": payload["status"]}
    return JSONResponse(
        content=payload,
        status_code=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@app.get("/api/health", tags=["Health"])
async def api_health_summary():
    return {"status": "online", "message": "MatchInfluence Engine V3 is running."}


# ==========================================
# Campaigns
# ==========================================

@app.post("/campaigns", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED, tags=["Campaigns"])
async def create_campaign(
    request: Request,
    campaign_in: CampaignCreate,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    new_campaign = Campaign(
        owner_id=current_user_id,
        **campaign_in.model_dump(exclude={"brief_text"}),
        brief_text=campaign_in.effective_brief_text,
    )
    db.add(new_campaign)
    await db.commit()
    await db.refresh(new_campaign)
    return new_campaign


async def compute_matching_context_version(db: AsyncSession) -> str:
    """Compute a compact version token across active ranking config, creator catalogue, and vector state."""
    inf_row = (
        await db.execute(
            text(
                """
                SELECT
                    count(*)::bigint AS cnt,
                    coalesce(max(updated_at)::text, '') AS max_upd,
                    coalesce(
                        bit_xor(
                            hashtextextended(
                                id::text
                                || ':' || coalesce(updated_at::text, '')
                                || ':' || coalesce(price_per_post::text, '')
                                || ':' || coalesce(engagement_rate::text, ''),
                                0
                            )
                        ),
                        0
                    )::bigint AS fp
                FROM influencers
                """
            )
        )
    ).one()

    outbox_row = (
        await db.execute(
            text(
                "SELECT count(*)::bigint AS cnt, coalesce(max(updated_at)::text, '') AS max_upd "
                "FROM vector_sync_outbox"
            )
        )
    ).one()

    vec_reg = await db.execute(text("SELECT to_regclass('public.influencer_vectors') IS NOT NULL"))
    has_vec_table = bool(vec_reg.scalar())
    vec_summary = "no_table"
    if has_vec_table:
        vec_row = (
            await db.execute(
                text(
                    """
                    SELECT
                        count(*)::bigint AS cnt,
                        coalesce(max(updated_at)::text, '') AS max_upd,
                        coalesce(max(model_version), '') AS max_mv,
                        coalesce(max(model_revision), '') AS max_mr,
                        coalesce(
                            bit_xor(
                                hashtextextended(
                                    influencer_id::text
                                    || ':' || coalesce(updated_at::text, '')
                                    || ':' || coalesce(model_version, '')
                                    || ':' || coalesce(model_revision, ''),
                                    0
                                )
                            ),
                            0
                        )::bigint AS fp
                    FROM influencer_vectors
                    """
                )
            )
        ).one()
        vec_summary = f"{vec_row.cnt}:{vec_row.max_upd}:{vec_row.max_mv}:{vec_row.max_mr}:{vec_row.fp}"

    payload = "|".join(
        [
            str(settings.MATCHING_ALGORITHM),
            f"{settings.MATCHING_RRF_DENSE_WEIGHT:.4f}",
            f"{settings.MATCHING_RRF_LEXICAL_WEIGHT:.4f}",
            str(settings.VECTOR_BACKEND),
            str(settings.EMBEDDING_BACKEND),
            str(settings.EMBEDDING_MODEL_NAME),
            str(settings.EMBEDDING_MODEL_REVISION),
            str(settings.ONNX_MODEL_FILENAME),
            f"inf={inf_row.cnt}:{inf_row.max_upd}:{inf_row.fp}",
            f"outbox={outbox_row.cnt}:{outbox_row.max_upd}",
            f"vec={vec_summary}",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@app.get("/campaigns", response_model=CampaignListResponse, tags=["Campaigns"])
async def list_campaigns(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    total_res = await db.execute(
        select(func.count()).select_from(Campaign).where(Campaign.owner_id == current_user_id)
    )
    total = int(total_res.scalar() or 0)

    res = await db.execute(
        select(Campaign)
        .where(Campaign.owner_id == current_user_id)
        .order_by(Campaign.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = res.scalars().all()
    ctx_version = await compute_matching_context_version(db)
    return CampaignListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        matching_context_version=ctx_version,
    )


@app.get("/campaigns/{campaign_id}", response_model=CampaignResponse, tags=["Campaigns"])
async def get_campaign(campaign_id: UUID, db: AsyncSession = Depends(get_db),
                       current_user_id: UUID = Depends(get_current_user_id)):
    campaign = await db.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.owner_id == current_user_id))
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return campaign


@app.put("/campaigns/{campaign_id}", response_model=CampaignResponse, tags=["Campaigns"])
async def update_campaign(campaign_id: UUID, request: Request, changes: CampaignUpdate,
                          db: AsyncSession = Depends(get_db),
                          current_user_id: UUID = Depends(get_current_user_id)):
    verify_csrf(request)
    rate_limiter.check(f"campaign-edit:{current_user_id}", max_requests=30, window_seconds=300)
    campaign = await db.scalar(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.owner_id == current_user_id).with_for_update()
    )
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    fields = changes.model_dump(exclude={"confirmed", "brief_text"})
    fields["brief_text"] = changes.effective_brief_text
    if any(getattr(campaign, key) != value for key, value in fields.items()):
        for key, value in fields.items():
            setattr(campaign, key, value)
        campaign.revision += 1
    await db.commit()
    return campaign


@app.post("/campaigns/analyze", response_model=AnalyzeBriefResponse, tags=["Campaigns"])
async def analyze_campaign_brief(
    request: Request,
    payload: AnalyzeBriefRequest,
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"ai-analyze:user:{current_user_id}", max_requests=20, window_seconds=300)
    rate_limiter.check("ai-analyze:global", max_requests=200, window_seconds=300)
    return await analyze_brief_intent(payload.prompt)


@app.post("/campaigns/generate", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED, tags=["Campaigns"])
async def generate_campaign(
    request: Request,
    payload: CampaignGenerateRequest,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    """
    Create a campaign from a brief. Never silently invents missing campaign parameters:
    if any required field is missing from AI extraction and not explicitly confirmed by
    the user, returns 422 with the extracted draft so the user can confirm.
    """
    verify_csrf(request)
    rate_limiter.check(f"ai-generate:user:{current_user_id}", max_requests=15, window_seconds=300)
    rate_limiter.check("ai-generate:global", max_requests=150, window_seconds=300)
    fields = ("niche", "audience", "budget", "target_reach", "currency")
    missing = [key for key in fields if getattr(payload, key) is None]
    if missing or not payload.confirmed:
        extracted = await extract_campaign_parameters(payload.prompt)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Please review and confirm all required campaign parameters before saving.",
                "requires_confirmation": True,
                "missing_fields": missing,
                "draft": {k: getattr(payload, k) if getattr(payload, k) is not None else extracted.get(k) for k in fields},
                "suggestions": extracted.get("suggestions", {}),
            },
        )

    new_campaign = Campaign(owner_id=current_user_id, **{k: getattr(payload, k) for k in fields},
                            brief_text=payload.prompt.strip())
    db.add(new_campaign)
    await db.commit()
    await db.refresh(new_campaign)
    return new_campaign


# ==========================================
# Influencers & Protected Ingestion
# ==========================================

@app.post("/influencers/ingest", tags=["Influencers"])
async def ingest_influencer(
    payload: IngestRequest,
    db: AsyncSession = Depends(get_db),
    _actor: str = Depends(require_admin_or_ingest_service),
):
    try:
        influencer_id = await IngestionScraperEngine.coordinate_live_ingestion(
            db, payload.target_id, payload.platform, force_refresh=payload.force_refresh
        )
        return {"status": "success", "influencer_id": influencer_id}
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Influencer ingestion failed: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream profile ingestion failed.")


@app.get("/influencers", response_model=InfluencerListResponse, tags=["Influencers"])
async def get_influencers(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    platform: Optional[str] = Query(default=None, pattern="^(youtube|instagram)$"),
    db: AsyncSession = Depends(get_db),
    _current_user_id: UUID = Depends(get_current_user_id),
):
    base_filter = []
    if platform:
        base_filter.append(Influencer.platform == platform)

    total_res = await db.execute(select(func.count()).select_from(Influencer).where(*base_filter))
    total = int(total_res.scalar() or 0)

    res = await db.execute(
        select(Influencer)
        .where(*base_filter)
        .order_by(Influencer.follower_count.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        InfluencerResponse.model_validate(influencer).model_copy(update={
            "has_engagement_metrics": bool(influencer.engagement_sample_size and influencer.has_engagement_metrics),
            "engagement_rate": influencer.engagement_rate if influencer.engagement_sample_size and influencer.has_engagement_metrics else None,
        })
        for influencer in res.scalars().all()
    ]
    return InfluencerListResponse(items=items, total=total, limit=limit, offset=offset)


# ==========================================
# Matching & Deduplicated Analytics
# ==========================================

@app.post("/match", response_model=MatchRunResponse, tags=["Matching"])
async def match_influencers(
    request: Request,
    payload: MatchRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    verify_csrf(request)
    rate_limiter.check(f"ai-match:user:{current_user_id}", max_requests=20, window_seconds=300)
    rate_limiter.check("ai-match:global", max_requests=200, window_seconds=300)
    try:
        match_run, results = await MatchingOrchestrator.find_best_matches(db, payload, current_user_id)
        ctx_version = await compute_matching_context_version(db)
        return MatchRunResponse(
            match_run_id=match_run.id,
            campaign_id=payload.campaign_id,
            ranking_algorithm_version=match_run.ranking_algorithm_version,
            matching_context_version=ctx_version,
            matches_found=len(results),
            results=results,
        )
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found.")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        logger.error("Matching error for campaign %s: %s", payload.campaign_id, exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Matching execution failed.")


@app.get("/campaigns/{campaign_id}/analytics", tags=["Analytics"])
async def get_campaign_analytics(
    campaign_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user_id: UUID = Depends(get_current_user_id),
):
    """
    Aggregates the LATEST MatchRun for the campaign so repeated /match calls never
    inflate or duplicate chart data. Full run history is returned separately in history_logs.
    """
    camp_res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.owner_id == current_user_id)
    )
    campaign = camp_res.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found.")

    runs = (await db.scalars(select(MatchRun).where(MatchRun.campaign_id == campaign_id)
                             .order_by(MatchRun.created_at.desc()).limit(100))).all()
    latest_run = next((run for run in runs if run.campaign_revision == campaign.revision), None)
    stale = latest_run is None and campaign.revision > 1

    if latest_run is not None:
        latest_results_res = await db.execute(
            select(MatchResult)
            .where(MatchResult.match_run_id == latest_run.id)
            .options(selectinload(MatchResult.influencer))
            .order_by(MatchResult.rank.asc())
        )
        latest_results = latest_results_res.scalars().all()
    elif not stale:
        # Legacy fallback for pre-MatchRun rows (deduplicate by influencer_id keeping most recent)
        legacy_res = await db.execute(
            select(MatchResult)
            .where(MatchResult.campaign_id == campaign_id)
            .options(selectinload(MatchResult.influencer))
            .order_by(MatchResult.created_at.desc())
        )
        seen = set()
        latest_results = []
        for mr in legacy_res.scalars().all():
            if mr.influencer_id not in seen:
                seen.add(mr.influencer_id)
                latest_results.append(mr)
    else:
        latest_results = []

    fit_authenticity_map = []
    cpe_ranking_temp = []
    history_logs = []

    for mr in latest_results:
        inf = mr.influencer
        if not inf:
            continue
        engagement_known = bool(inf.engagement_sample_size and mr.engagement_available)
        authenticity_known = engagement_known or (inf.follower_count > 0 and inf.following_count > 0)
        comparable_cpe = mr.cpe if engagement_known and campaign.currency and campaign.currency == inf.price_currency else None
        fit_authenticity_map.append(
            {
                "username": inf.username,
                "platform": inf.platform,
                "x_authenticity": mr.authenticity_score if authenticity_known else None,
                "y_composite_fit": mr.composite_score,
                "relevance_score": mr.relevance_score,
                "data_confidence": mr.data_confidence,
                "data_confidence_tier": mr.data_confidence_tier,
                "z_reach": inf.follower_count,
                "budget_fit": mr.budget_fit,
                "reach_fit": mr.reach_fit,
            }
        )
        cpe_ranking_temp.append(
            {
                "username": inf.username,
                "platform": inf.platform,
                "cpe": comparable_cpe,
                "pricing_available": bool(mr.pricing_available and inf.price_currency),
                "followers": inf.follower_count,
            }
        )
        history_logs.append(
            {
                "match_id": str(mr.id),
                "match_run_id": str(mr.match_run_id) if mr.match_run_id else None,
                "username": inf.username,
                "platform": inf.platform,
                "rank": mr.rank,
                "composite_score": mr.composite_score,
                "authenticity_score": mr.authenticity_score if authenticity_known else None,
                "semantic_score": mr.semantic_score,
                "relevance_score": mr.relevance_score,
                "data_confidence": mr.data_confidence,
                "data_confidence_tier": mr.data_confidence_tier,
                "data_quality_reasons": list(mr.data_quality_reasons or []),
                "recommendation_evidence": list(mr.recommendation_evidence or []),
                "explanation_source": mr.explanation_source,
                "cpe": comparable_cpe,
                "pricing_available": bool(mr.pricing_available and inf.price_currency),
                "engagement_available": engagement_known,
                "created_at": mr.created_at.isoformat() if mr.created_at else None,
            }
        )

    cpe_ranking = sorted(
        cpe_ranking_temp,
        key=lambda item: float("inf") if (item["cpe"] is None or item["cpe"] <= 0) else item["cpe"],
    )

    rel_vals = [float(mr.relevance_score) for mr in latest_results if mr.relevance_score is not None]
    conf_vals = [float(mr.data_confidence) for mr in latest_results if mr.data_confidence is not None]
    data_coverage_summary = {
        "total_matched": len(history_logs),
        "high_confidence_count": sum(1 for h in history_logs if h["data_confidence_tier"] == "High"),
        "medium_confidence_count": sum(1 for h in history_logs if h["data_confidence_tier"] == "Medium"),
        "low_confidence_count": sum(1 for h in history_logs if h["data_confidence_tier"] == "Low"),
        "avg_relevance_score": round(sum(rel_vals) / len(rel_vals), 2) if rel_vals else None,
        "avg_data_confidence": round(sum(conf_vals) / len(conf_vals), 2) if conf_vals else None,
        "engagement_available_count": sum(1 for h in history_logs if h["engagement_available"]),
        "pricing_available_count": sum(1 for h in history_logs if h["pricing_available"]),
    }

    return {
        "campaign_id": str(campaign_id),
        "latest_match_run_id": str(latest_run.id) if latest_run else None,
        "ranking_algorithm_version": latest_run.ranking_algorithm_version if latest_run else None,
        "currency": campaign.currency,
        "stale": stale,
        "data_coverage_summary": data_coverage_summary,
        "match_runs": [
            {
                "id": str(run.id),
                "revision": run.campaign_revision,
                "ranking_algorithm_version": run.ranking_algorithm_version,
                "matches_found": run.matches_found,
                "created_at": run.created_at.isoformat(),
            }
            for run in runs
        ],
        "fit_authenticity_map": fit_authenticity_map,
        "cpe_ranking": cpe_ranking,
        "history_logs": history_logs,
    }


# ==========================================
# Single-Service Static SPA Serving (Production)
# ==========================================

_API_PREFIXES = ("auth", "campaigns", "influencers", "match", "health", "api", "docs", "redoc", "openapi.json")
_dist_path = Path(settings.STATIC_DIST_DIR)

if _dist_path.is_dir() and (_dist_path / "index.html").is_file():
    assets_dir = _dist_path / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        first_seg = full_path.split("/", 1)[0]
        if first_seg in _API_PREFIXES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        candidate = (_dist_path / full_path).resolve()
        if full_path and str(candidate).startswith(str(_dist_path.resolve())) and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_dist_path / "index.html"))
else:
    @app.get("/", tags=["Health"])
    async def root_status():
        return {"status": "online", "message": "MatchInfluence Engine V3 is running."}
