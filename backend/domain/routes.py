"""Compose donation intake, physical tests, calibration and verified routing."""
from fastapi import APIRouter
from domain import donation_routes, estimate_routes, retest_routes, routing_routes, test_routes

router = APIRouter()
for group in (donation_routes, test_routes, estimate_routes, retest_routes, routing_routes):
    router.include_router(group.router)
