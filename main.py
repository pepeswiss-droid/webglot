"""
SwissLingua Leads — Automated multilingual outreach system for Swiss businesses
"""
from fastapi import FastAPI, Request, Form, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager
import asyncio
from datetime import datetime

from database import init_db, get_db, Lead, ScrapeJob, Settings as DBSettings
from scraper import run_scrape_job, check_website_languages
from outreach import send_email_outreach, submit_contact_form
from scheduler import start_scheduler, stop_scheduler
from config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="SwissLingua Leads", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ─────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    db = get_db()
    total_leads = db.query(Lead).count()
    pending_leads = db.query(Lead).filter(Lead.status == "pending").count()
    approved_leads = db.query(Lead).filter(Lead.status == "approved").count()
    sent_leads = db.query(Lead).filter(Lead.status == "sent").count()
    jobs = db.query(ScrapeJob).order_by(ScrapeJob.created_at.desc()).limit(5).all()
    recent_leads = db.query(Lead).order_by(Lead.created_at.desc()).limit(8).all()
    db.close()

    potential_revenue = pending_leads * 2500
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "total_leads": total_leads,
        "pending_leads": pending_leads,
        "approved_leads": approved_leads,
        "sent_leads": sent_leads,
        "potential_revenue": potential_revenue,
        "jobs": jobs,
        "recent_leads": recent_leads,
    })


# ─────────────────────────────────────────────
# SCRAPE JOBS
# ─────────────────────────────────────────────
@app.get("/jobs", response_class=HTMLResponse)
async def jobs_page(request: Request):
    db = get_db()
    jobs = db.query(ScrapeJob).order_by(ScrapeJob.created_at.desc()).all()
    db.close()
    return templates.TemplateResponse("jobs.html", {"request": request, "jobs": jobs})


@app.post("/jobs/create")
async def create_job(
    background_tasks: BackgroundTasks,
    city: str = Form(...),
    niche: str = Form(...),
    max_results: int = Form(100),
    auto_send: bool = Form(False),
):
    db = get_db()
    job = ScrapeJob(
        city=city,
        niche=niche,
        max_results=max_results,
        auto_send=auto_send,
        status="queued",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    job_id = job.id
    db.close()

    background_tasks.add_task(run_scrape_job, job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_detail(request: Request, job_id: int):
    db = get_db()
    job = db.query(ScrapeJob).filter(ScrapeJob.id == job_id).first()
    if not job:
        raise HTTPException(404)
    leads = db.query(Lead).filter(Lead.job_id == job_id).all()
    db.close()
    return templates.TemplateResponse("job_detail.html", {
        "request": request, "job": job, "leads": leads
    })


# ─────────────────────────────────────────────
# LEADS
# ─────────────────────────────────────────────
@app.get("/leads", response_class=HTMLResponse)
async def leads_page(request: Request, status: str = "all", page: int = 1):
    db = get_db()
    q = db.query(Lead)
    if status != "all":
        q = q.filter(Lead.status == status)
    total = q.count()
    per_page = 25
    leads = q.order_by(Lead.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    db.close()
    return templates.TemplateResponse("leads.html", {
        "request": request,
        "leads": leads,
        "status": status,
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
    })


@app.get("/leads/{lead_id}", response_class=HTMLResponse)
async def lead_detail(request: Request, lead_id: int):
    db = get_db()
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404)
    db.close()
    return templates.TemplateResponse("lead_detail.html", {"request": request, "lead": lead})


@app.post("/leads/{lead_id}/approve")
async def approve_lead(lead_id: int, message: str = Form(...)):
    db = get_db()
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404)
    lead.status = "approved"
    lead.outreach_message = message
    db.commit()
    db.close()
    return RedirectResponse(url=f"/leads/{lead_id}", status_code=303)


@app.post("/leads/{lead_id}/send")
async def send_to_lead(background_tasks: BackgroundTasks, lead_id: int):
    db = get_db()
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead or lead.status != "approved":
        raise HTTPException(400, "Lead must be approved first")
    lead.status = "sending"
    db.commit()
    db.close()
    background_tasks.add_task(_send_outreach, lead_id)
    return RedirectResponse(url=f"/leads/{lead_id}", status_code=303)


@app.post("/leads/{lead_id}/reject")
async def reject_lead(lead_id: int):
    db = get_db()
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if lead:
        lead.status = "rejected"
        db.commit()
    db.close()
    return RedirectResponse(url="/leads", status_code=303)


async def _send_outreach(lead_id: int):
    db = get_db()
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        return

    results = []
    if lead.email:
        ok = await send_email_outreach(lead)
        results.append(f"email:{'ok' if ok else 'fail'}")
    if lead.website:
        ok = await submit_contact_form(lead)
        results.append(f"form:{'ok' if ok else 'fail'}")

    lead.status = "sent" if any("ok" in r for r in results) else "failed"
    lead.sent_at = datetime.utcnow()
    lead.outreach_log = " | ".join(results)
    db.commit()
    db.close()


# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────
@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    db = get_db()
    s = db.query(DBSettings).first() or DBSettings()
    db.close()
    return templates.TemplateResponse("settings.html", {"request": request, "s": s})


@app.post("/settings")
async def save_settings(
    apify_token: str = Form(""),
    smtp_host: str = Form(""),
    smtp_port: int = Form(587),
    smtp_user: str = Form(""),
    smtp_pass: str = Form(""),
    smtp_from: str = Form(""),
    daily_limit: int = Form(20),
    schedule_hour: int = Form(9),
):
    db = get_db()
    s = db.query(DBSettings).first()
    if not s:
        s = DBSettings()
        db.add(s)
    s.apify_token = apify_token
    s.smtp_host = smtp_host
    s.smtp_port = smtp_port
    s.smtp_user = smtp_user
    s.smtp_pass = smtp_pass
    s.smtp_from = smtp_from
    s.daily_limit = daily_limit
    s.schedule_hour = schedule_hour
    db.commit()
    db.close()
    return RedirectResponse(url="/settings?saved=1", status_code=303)


# ─────────────────────────────────────────────
# API
# ─────────────────────────────────────────────
@app.get("/api/stats")
async def api_stats():
    db = get_db()
    stats = {
        "total": db.query(Lead).count(),
        "pending": db.query(Lead).filter(Lead.status == "pending").count(),
        "sent": db.query(Lead).filter(Lead.status == "sent").count(),
        "revenue_potential": db.query(Lead).filter(Lead.status == "pending").count() * 2500,
    }
    db.close()
    return stats


@app.get("/api/job/{job_id}/status")
async def job_status(job_id: int):
    db = get_db()
    job = db.query(ScrapeJob).filter(ScrapeJob.id == job_id).first()
    if not job:
        raise HTTPException(404)
    result = {"status": job.status, "leads_found": job.leads_found, "progress": job.progress}
    db.close()
    return result
