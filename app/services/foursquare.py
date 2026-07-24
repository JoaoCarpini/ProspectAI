import httpx
import os
from dotenv import load_dotenv

load_dotenv()

FOURSQUARE_API_KEY = os.getenv("FOURSQUARE_API_KEY")
FOURSQUARE_BASE_URL = "https://places-api.foursquare.com/places/search"


async def search_companies(segment: str, city: str, state: str, limit: int = 10):
    headers = {
        "Authorization": f"Bearer {FOURSQUARE_API_KEY}",
        "Accept": "application/json",
        "X-Places-Api-Version": "2025-06-17"
    }

    params = {
        "query": segment,
        "near": f"{city}, {state}, Brasil",
        "limit": limit,
        "fields": "fsq_place_id,name,location,tel,website,social_media"
    }

    async with httpx.AsyncClient() as client:
        response = await client.get(FOURSQUARE_BASE_URL, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()

    companies = []
    for place in data.get("results", []):
        location = place.get("location", {})
        social = place.get("social_media", {})
        companies.append({
            "name": place.get("name"),
            "google_place_id": place.get("fsq_place_id"),
            "phone": place.get("tel"),
            "website": place.get("website"),
            "instagram": social.get("instagram"),
            "city": location.get("locality") or city,
            "state": location.get("region") or state,
            "segment": segment,
        })

    return companies