"""
scraper.py — Apify Google Maps + multilingual website detection
"""
import asyncio
import aiohttp
import re
from datetime import datetime
from typing import Optional

from database import get_db, Lead, ScrapeJob, Settings
from outreach import generate_outreach_message


APIFY_ACTOR = "compass~crawler-google-places"

# Language detection keywords per language
LANG_SIGNALS = {
    "de": ["hreflang=\"de\"", "hreflang='de'", "/de/", "?lang=de", "?language=de",
            "auf deutsch", "sprache", "german version", "deutsch"],
    "fr": ["hreflang=\"fr\"", "hreflang='fr'", "/fr/", "?lang=fr", "?language=fr",
            "en français", "langue", "french version", "français"],
    "it": ["hreflang=\"it\"", "hreflang='it'", "/it/", "?lang=it", "?language=it",
            "in italiano", "lingua", "italian version", "italiano"],
    "rm": ["hreflang=\"rm\"", "hreflang='rm'", "/rm/", "?lang=rm",
            "rumantsch", "romansh", "rätoromanisch"],
    "en": ["hreflang=\"en\"", "hreflang='en'", "/en/", "?lang=en", "english"],
}


def get_apify_token() -> str:
    db = get_db()
    s = db.query(Settings).first()
    db.close()
    return s.apify_token if s else ""


def detect_region_lang(address: str) -> str:
    """Guess the primary language from address/city"""
    addr = (address or "").lower()
    fr_cities = ["genf", "genève", "geneva", "lausanne", "vaud", "neuchâtel", "neuchatel",
                 "fribourg", "freiburg", "jura", "sion", "sitten", "delémont"]
    it_cities = ["lugano", "ticino", "bellinzona", "locarno", "mendrisio", "chiasso"]
    if any(c in addr for c in fr_cities):
        return "fr"
    if any(c in addr for c in it_cities):
        return "it"
    return "de"


async def check_website_languages(url: str, session: aiohttp.ClientSession) -> dict:
    """
    Fetch a website's homepage and detect which Swiss languages it supports.
    Returns dict with languages_found, languages_missing, is_multilingual, method.
    """
    result = {
        "accessible": False,
        "languages_found": [],
        "languages_missing": [],
        "is_multilingual": False,
        "detection_method": "none",
        "error": None,
    }

    if not url:
        return result

    if not url.startswith("http"):
        url = "https://" + url

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "de-CH,de;q=0.9",
        }
        timeout = aiohttp.ClientTimeout(total=12)
        async with session.get(url, headers=headers, timeout=timeout,
                               allow_redirects=True, ssl=False) as resp:
            if resp.status not in (200, 301, 302):
                result["error"] = f"HTTP {resp.status}"
                return result

            html = await resp.text(encoding="utf-8", errors="ignore")
            html_lower = html.lower()
            result["accessible"] = True

            found = set()
            method = "keyword"

            # Priority 1: hreflang tags (most reliable)
            hreflang_matches = re.findall(r'hreflang=["\']([^"\']+)["\']', html_lower)
            if hreflang_matches:
                for lang_tag in hreflang_matches:
                    code = lang_tag.split("-")[0].lower()
                    if code in LANG_SIGNALS:
                        found.add(code)
                if found:
                    method = "hreflang"

            # Priority 2: <html lang="...">
            if not found:
                m = re.search(r'<html[^>]+lang=["\']([^"\']+)["\']', html_lower)
                if m:
                    code = m.group(1).split("-")[0].lower()
                    if code in LANG_SIGNALS:
                        found.add(code)
                    method = "html-tag"

            # Priority 3: Keyword scan in full HTML
            if len(found) < 2:
                for lang_code, signals in LANG_SIGNALS.items():
                    for signal in signals:
                        if signal in html_lower:
                            found.add(lang_code)
                            break
                if found and method == "none":
                    method = "keyword"

            # Swiss private businesses: check DE/FR/IT (Romansh not required)
            target = {"de", "fr", "it"}
            result["languages_found"] = sorted(list(found & target | (found - target)))
            result["languages_missing"] = sorted(list(target - found))
            result["is_multilingual"] = len(found & target) >= 3
            result["detection_method"] = method

    except asyncio.TimeoutError:
        result["error"] = "timeout"
    except Exception as e:
        result["error"] = str(e)[:100]

    return result


async def run_scrape_job(job_id: int):
    """
    Main pipeline: Apify GMB scrape → language check → save leads
    """
    db = get_db()
    job = db.query(ScrapeJob).filter(ScrapeJob.id == job_id).first()
    if not job:
        db.close()
        return

    job.status = "running"
    job.progress = 5
    db.commit()

    token = get_apify_token()
    if not token:
        job.status = "failed"
        job.error_msg = "No Apify token configured. Go to Settings."
        db.commit()
        db.close()
        return

    try:
        # ── STEP 1: Run Apify actor ──────────────────────────
        actor_input = {
            "searchStringsArray": [job.niche],
            "locationQuery": f"{job.city}, Switzerland",
            "maxCrawledPlacesPerSearch": job.max_results,
            "language": "de",
            "scrapeReviews": False,
            "scrapeImages": False,
            "exportPlaceUrls": False,
        }

        async with aiohttp.ClientSession() as session:
            # Start run
            run_url = f"https://api.apify.com/v2/acts/{APIFY_ACTOR}/runs?token={token}"
            async with session.post(run_url, json=actor_input) as resp:
                if resp.status not in (200, 201):
                    err = await resp.text()
                    raise Exception(f"Apify error {resp.status}: {err[:200]}")
                run_data = await resp.json()
                run_id = run_data["data"]["id"]
                dataset_id = run_data["data"]["defaultDatasetId"]

            job.apify_run_id = run_id
            job.progress = 15
            db.commit()

            # Poll until done
            status_url = f"https://api.apify.com/v2/actor-runs/{run_id}?token={token}"
            for attempt in range(120):  # max 20 min
                await asyncio.sleep(10)
                async with session.get(status_url) as resp:
                    status_data = await resp.json()
                    apify_status = status_data["data"]["status"]
                    if apify_status == "SUCCEEDED":
                        break
                    if apify_status in ("FAILED", "ABORTED", "TIMED-OUT"):
                        raise Exception(f"Apify run {apify_status}")
                job.progress = min(15 + attempt, 60)
                db.commit()

            # Fetch results
            items_url = f"https://api.apify.com/v2/datasets/{dataset_id}/items?token={token}&format=json&limit=1000"
            async with session.get(items_url) as resp:
                businesses = await resp.json()

            job.progress = 65
            db.commit()

            # ── STEP 2: Language check ───────────────────────
            leads_created = 0
            total = len(businesses)

            for i, biz in enumerate(businesses):
                website = biz.get("website") or ""
                if not website:
                    continue  # skip businesses without a website

                lang_result = await check_website_languages(website, session)

                # Only create lead if website is NOT already multilingual
                if not lang_result["accessible"]:
                    continue
                if lang_result["is_multilingual"]:
                    continue  # Already has 3+ languages, not a prospect

                address = biz.get("address") or biz.get("city") or ""
                region_lang = detect_region_lang(address)

                # Build lead data
                lead_data = {
                    "business_name": biz.get("title", ""),
                    "website": website,
                    "email": biz.get("email") or extract_email_from_biz(biz),
                    "phone": biz.get("phone") or biz.get("phoneUnformatted") or "",
                    "address": address,
                    "city": job.city,
                    "category": biz.get("categoryName") or biz.get("category") or "",
                    "rating": biz.get("totalScore"),
                    "reviews_count": biz.get("reviewsCount") or 0,
                    "gmb_url": biz.get("url") or "",
                    "languages_found": ",".join(lang_result["languages_found"]),
                    "languages_missing": ",".join(lang_result["languages_missing"]),
                    "is_multilingual": False,
                    "detection_method": lang_result["detection_method"],
                    "region_lang": region_lang,
                    "job_id": job_id,
                    "status": "pending",
                }

                # Generate outreach message
                lead_data["outreach_message"] = generate_outreach_message(
                    biz_name=lead_data["business_name"],
                    languages_found=lang_result["languages_found"],
                    languages_missing=lang_result["languages_missing"],
                    lang=region_lang,
                )

                lead = Lead(**lead_data)
                db.add(lead)
                leads_created += 1

                job.progress = 65 + int((i / total) * 30)
                if i % 10 == 0:
                    db.commit()

                # Small delay to be polite to target websites
                await asyncio.sleep(0.3)

            db.commit()

        job.status = "done"
        job.progress = 100
        job.leads_found = leads_created
        job.finished_at = datetime.utcnow()
        db.commit()

    except Exception as e:
        job.status = "failed"
        job.error_msg = str(e)[:500]
        db.commit()
    finally:
        db.close()


def extract_email_from_biz(biz: dict) -> str:
    """Try to find email from business data"""
    for key in ("email", "emails", "contactEmail"):
        val = biz.get(key)
        if val:
            if isinstance(val, list):
                return val[0] if val else ""
            return str(val)
    return ""
