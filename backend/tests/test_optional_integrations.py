import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:27017")
os.environ.setdefault("DB_NAME", "crednova_test")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import location_service
import mapbox_service
import sms_service
from core import PIN_GEO


def test_sms_is_never_sent_without_explicit_opt_in():
    result = asyncio.run(sms_service.send_customer_reminder(
        to="9876543210", name="Test Customer", loan_number="LN12345", amount=1000,
        due_text="is overdue", opted_in=False,
    ))
    assert result["status"] == "skipped_no_consent"


def test_address_without_mapbox_uses_explicit_pincode_fallback(monkeypatch):
    monkeypatch.setattr(mapbox_service, "TOKEN", "")
    result = asyncio.run(mapbox_service.geocode_address("1 Sample Road, Pune"))
    assert result["coordinates"] is None
    assert result["source"] == "pincode"
    assert "MAPBOX_ACCESS_TOKEN" in result["reason"]


def test_route_estimates_change_agent_order(monkeypatch):
    async def driving_matrix(_destination, sources):
        return {
            "agent-a": {"distance_km": 5.0, "travel_minutes": 12},
            "agent-b": {"distance_km": 10.0, "travel_minutes": 20},
        }

    monkeypatch.setattr(location_service, "driving_matrix", driving_matrix)
    timestamp = datetime.now(timezone.utc).isoformat()
    agents = [
        {"id": "agent-a", "name": "A", "available": True, "capacity": 10, "on_duty": True,
         "location": {"lat": 19.0, "lng": 72.9, "at": timestamp}},
        {"id": "agent-b", "name": "B", "available": True, "capacity": 10, "on_duty": True,
         "location": {"lat": 19.2, "lng": 72.9, "at": timestamp}},
    ]
    case = {"lat": 19.2, "lng": 72.9}
    ranked = asyncio.run(location_service.rank_agents_with_routes(case, agents, {"agent-a": 0, "agent-b": 0}))
    assert ranked[0]["agent_id"] == "agent-a"
    assert ranked[0]["distance_method"] == "road"
    assert ranked[0]["travel_minutes"] == 12


def test_route_matrix_uses_nearest_covered_pin_for_area_agent(monkeypatch):
    pins = list(PIN_GEO)[:2]
    destination_pin = PIN_GEO[pins[0]]
    captured_sources = []

    async def driving_matrix(_destination, sources):
        captured_sources.extend(sources)
        return {agent_id: {"distance_km": 1.0, "travel_minutes": 2} for agent_id, _ in sources}

    monkeypatch.setattr(location_service, "driving_matrix", driving_matrix)
    agent = {"id": "area-agent", "name": "Area", "available": True, "capacity": 10, "on_duty": False, "pin_codes": pins}
    case = {"lat": destination_pin[1], "lng": destination_pin[2], "pin_code": pins[0]}
    asyncio.run(location_service.rank_agents_with_routes(case, [agent], {"area-agent": 0}))

    assert captured_sources[0][1]["lat"] == destination_pin[1]
    assert captured_sources[0][1]["lng"] == destination_pin[2]
