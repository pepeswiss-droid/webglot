# 🇨🇭 SwissLingua Leads

**Automated lead generation for Swiss businesses without multilingual websites.**

Finds businesses on Google Maps → checks if their site supports DE/FR/IT → you review and approve a personalized outreach message → sends via email + contact form.

Price offer: **2.500 CHF** for 4-language website translation.

---

## 🚀 Deploy on Render (free, 10 minutes)

### Step 1 — Get Apify token (free)
1. Sign up at [apify.com](https://apify.com) — free plan includes $5 (~500 businesses)
2. Go to **Console → Settings → Integrations** → copy your API token

### Step 2 — Push to GitHub
```bash
cd swisslingua
git init
git add .
git commit -m "Initial commit"
# Create a repo on github.com, then:
git remote add origin https://github.com/YOUR_USER/swisslingua.git
git push -u origin main
```

### Step 3 — Deploy on Render
1. Go to [dashboard.render.com](https://dashboard.render.com) → **New → Web Service**
2. Connect your GitHub repo
3. Render auto-detects the `Dockerfile` → click **Deploy**
4. Under **Disks**, add a disk: mount path `/data`, size 1GB (free tier)
5. Your app is live at `https://swisslingua-leads.onrender.com`

> ⚠️ Free Render tier sleeps after 15min inactivity. For always-on, upgrade to $7/mo Starter plan.

### Step 4 — Configure
1. Open your Render URL → go to **Settings**
2. Paste your Apify token
3. Add Gmail + App Password ([myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords))

### Step 5 — First Scrape
1. **Scrape Jobs** → City: Zürich, Niche: Zahnarzt, Max: 100
2. Wait ~5 minutes
3. **Leads** → review pending leads → approve messages → send

---

## 🔄 Full Pipeline

```
Apify scrapes Google Maps (name, website, phone, address)
         ↓
Language detector checks each website for DE/FR/IT
         ↓
Generates personalized message in local language (DE/FR/IT)
         ↓
Dashboard: you review → edit if needed → Approve
         ↓
Send: Email (SMTP) + Contact Form (Playwright auto-fill)
```

---

## 💰 Business Model

| | |
|---|---|
| Price per client | **2.500 CHF** |
| Your cost (AI translation + 2-3h work) | ~200–400 CHF |
| Gross margin | ~85% |
| 10 clients/month | **25.000 CHF** |

**Best niches:** Zahnarzt, Hotel, Anwalt, Immobilien, Restaurant, Apotheke

**Best cities:** Zürich, Bern, Basel, Geneva, Lugano, Lausanne

---

## 📁 Structure

```
main.py          FastAPI app — all routes
database.py      SQLAlchemy models: Lead, ScrapeJob, Settings
scraper.py       Apify integration + hreflang/keyword language detection
outreach.py      SMTP email + Playwright contact form + message templates (DE/FR/IT)
scheduler.py     Daily automated scrape jobs via APScheduler
templates/       Jinja2 HTML — Swiss Style dashboard (black/red/white)
Dockerfile       Production-ready container
render.yaml      Render deploy config
```

---

## 🛠️ Local Development

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env   # add your keys
uvicorn main:app --reload
# → http://localhost:8000
```

---

## 📬 Phase 2 — WhatsApp Business

After getting Meta Business API approval (~2 weeks):
- Apply at [business.facebook.com](https://business.facebook.com)
- WhatsApp token + Phone ID fields are ready in the Settings model
- Enables sending to businesses that only have a phone number (no email)

---

Built for the Swiss market 🇨🇭 — DE · FR · IT · RM
