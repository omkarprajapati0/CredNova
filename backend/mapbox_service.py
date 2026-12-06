import logging
import os

import httpx

logger = logging.getLogger("crednova.mapbox")
TOKEN = os.environ.get("MAPBOX_ACCESS_TOKEN", "")


async def geocode_address(address: str) -> dict:
    if not address.strip():
        return {"coordinates": None, "source": "pincode"}
    if not TOKEN:
        return {"coordinates": None, "source": "pincode", "reason": "MAPBOX_ACCESS_TOKEN is not configured"}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                "https://api.mapbox.com/search/geocode/v6/forward",
                params={"q": address, "country": "IN", "limit": 1, "permanent": "true", "access_token": TOKEN},
            )
            response.raise_for_status()
            features = response.json().get("features", [])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Mapbox geocoding failed: %s", exc)
        return {"coordinates": None, "source": "pincode", "reason": "Mapbox geocoding request failed"}
    if not features:
        return {"coordinates": None, "source": "pincode", "reason": "No Mapbox match; using PIN-code location"}
    lng, lat = features[0]["geometry"]["coordinates"]
    return {"coordinates": {"lat": lat, "lng": lng}, "source": "mapbox"}


async def driving_matrix(destination: dict, sources: list[tuple[str, dict]]) -> dict[str, dict]:
    """Return road distance and travel time from each source to one destination."""
    if not TOKEN or not sources or destination.get("lat") is None or destination.get("lng") is None:
        return {}
    out = {}
    async with httpx.AsyncClient(timeout=15) as client:
        for start in range(0, len(sources), 24):
            batch = sources[start:start + 24]
            coordinates = [f"{pos['lng']},{pos['lat']}" for _, pos in batch]
            coordinates.append(f"{destination['lng']},{destination['lat']}")
            target = len(coordinates) - 1
            try:
                response = await client.get(
                    f"https://api.mapbox.com/directions-matrix/v1/mapbox/driving/{';'.join(coordinates)}",
                    params={
                        "sources": ";".join(str(i) for i in range(target)),
                        "destinations": str(target),
                        "annotations": "distance,duration",
                        "access_token": TOKEN,
                    },
                )
                response.raise_for_status()
                data = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Mapbox driving matrix failed: %s", exc)
                continue
            distances = data.get("distances", [])
            durations = data.get("durations", [])
            for index, (agent_id, _) in enumerate(batch):
                distance = distances[index][0] if index < len(distances) and distances[index] else None
                duration = durations[index][0] if index < len(durations) and durations[index] else None
                if distance is not None and duration is not None:
                    out[agent_id] = {"distance_km": round(distance / 1000, 1), "travel_minutes": round(duration / 60)}
    return out
