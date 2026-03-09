from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./swisslingua.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, index=True)

    # Business info
    business_name = Column(String, nullable=False)
    website = Column(String)
    email = Column(String)
    phone = Column(String)
    address = Column(String)
    city = Column(String)
    category = Column(String)
    rating = Column(Float)
    reviews_count = Column(Integer)
    gmb_url = Column(String)

    # Language analysis
    languages_found = Column(String)      # "de,fr" comma-separated
    languages_missing = Column(String)    # "it,fr"
    is_multilingual = Column(Boolean, default=False)
    detection_method = Column(String)

    # Outreach
    region_lang = Column(String, default="de")   # Primary lang for message
    outreach_message = Column(Text)
    status = Column(String, default="pending")   # pending|approved|sending|sent|failed|rejected
    sent_at = Column(DateTime)
    outreach_log = Column(String)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ScrapeJob(Base):
    __tablename__ = "scrape_jobs"

    id = Column(Integer, primary_key=True, index=True)
    city = Column(String)
    niche = Column(String)
    max_results = Column(Integer, default=100)
    auto_send = Column(Boolean, default=False)
    status = Column(String, default="queued")   # queued|running|done|failed
    leads_found = Column(Integer, default=0)
    progress = Column(Integer, default=0)       # 0-100
    apify_run_id = Column(String)
    error_msg = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime)


class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, default=1)
    apify_token = Column(String, default="")
    smtp_host = Column(String, default="smtp.gmail.com")
    smtp_port = Column(Integer, default=587)
    smtp_user = Column(String, default="")
    smtp_pass = Column(String, default="")
    smtp_from = Column(String, default="")
    daily_limit = Column(Integer, default=20)
    schedule_hour = Column(Integer, default=9)
    # wa_token and wa_phone_id reserved for Phase 2 (WhatsApp Business)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    return SessionLocal()
