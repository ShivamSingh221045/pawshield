"""Volunteer profile and privacy-safe nearby lookup routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import AuthUser, get_current_user, get_volunteer_service
from app.schemas.volunteer import (
    NearbyVolunteersResponse,
    UpsertVolunteerRequest,
    Volunteer,
)
from app.services.volunteer_service import VolunteerService

router = APIRouter(prefix="/volunteers", tags=["volunteers"])


@router.post(
    "",
    response_model=Volunteer,
    summary="Register or update the authenticated volunteer's profile",
)
def upsert_volunteer(
    payload: UpsertVolunteerRequest,
    user: AuthUser = Depends(get_current_user),
    service: VolunteerService = Depends(get_volunteer_service),
) -> Volunteer:
    return service.upsert_profile(volunteer_id=user.user_id, payload=payload)


@router.get(
    "/me",
    response_model=Volunteer,
    summary="Return the authenticated volunteer's profile",
)
def get_my_profile(
    user: AuthUser = Depends(get_current_user),
    service: VolunteerService = Depends(get_volunteer_service),
) -> Volunteer:
    return service.get_my_profile(volunteer_id=user.user_id)


@router.get(
    "/nearby",
    response_model=NearbyVolunteersResponse,
    summary="Find eligible available volunteers near coordinates (restricted; privacy-safe)",
)
def get_nearby_volunteers(
    latitude: float = Query(ge=-90.0, le=90.0),
    longitude: float = Query(ge=-180.0, le=180.0),
    radius_km: float = Query(default=10.0, gt=0.0, le=100.0),
    user: AuthUser = Depends(get_current_user),
    service: VolunteerService = Depends(get_volunteer_service),
) -> NearbyVolunteersResponse:
    _ = user  # Auth required to prevent unauthenticated volunteer enumeration.
    return service.find_nearby(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
    )
