"""
outreach.py — Email sending, contact form submission, message generation
"""
import smtplib
import asyncio
import aiohttp
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
import re

from database import get_db, Settings


# ─────────────────────────────────────────────
# MESSAGE TEMPLATES
# ─────────────────────────────────────────────
LANG_NAMES = {
    "de": {"de": "Deutsch", "fr": "Französisch", "it": "Italienisch", "rm": "Rätoromanisch"},
    "fr": {"de": "allemand", "fr": "français", "it": "italien", "rm": "romanche"},
    "it": {"de": "tedesco", "fr": "francese", "it": "italiano", "rm": "romancio"},
}

TEMPLATES = {
    "de": """\
Guten Tag,

beim Besuch Ihrer Website ist mir aufgefallen, dass sie derzeit nur in {found_str} verfügbar ist.

Die Schweiz hat 4 offizielle Sprachen – und {missing_pct}% der Schweizer Bevölkerung spricht primär {missing_str}. Diese potenziellen Kunden können Ihr Angebot momentan nicht vollständig nutzen.

Wir übersetzen und integrieren Ihre Website professionell in alle 4 Landessprachen (Deutsch, Französisch, Italienisch und Rätoromanisch) – für einen Pauschalpreis von **2.500 CHF**, einmalig, ohne versteckte Kosten.

Was ist enthalten:
• Professionelle Übersetzung durch Muttersprachler + KI-gestützte Qualitätskontrolle
• Technische Integration in Ihre bestehende Website
• SEO-Optimierung für alle Sprachversionen
• 30 Tage Support nach Fertigstellung

Darf ich Ihnen ein konkretes Angebot zusenden oder einen kurzen 15-minütigen Termin vorschlagen?

Freundliche Grüsse
""",

    "fr": """\
Bonjour,

En visitant votre site web, j'ai remarqué qu'il est actuellement disponible uniquement en {found_str}.

La Suisse compte 4 langues officielles – et {missing_pct}% de la population suisse parle principalement {missing_str}. Ces clients potentiels ne peuvent pas accéder pleinement à votre offre actuellement.

Nous proposons une traduction professionnelle et l'intégration technique de votre site dans les 4 langues nationales (allemand, français, italien et romanche) pour un forfait de **2.500 CHF**, unique, sans frais cachés.

Ce qui est inclus :
• Traduction professionnelle par des locuteurs natifs + contrôle qualité assisté par IA
• Intégration technique dans votre site web existant
• Optimisation SEO pour toutes les versions linguistiques
• 30 jours de support après livraison

Puis-je vous envoyer une offre détaillée ou vous proposer un rendez-vous de 15 minutes ?

Cordialement
""",

    "it": """\
Buongiorno,

Visitando il vostro sito web, ho notato che è attualmente disponibile solo in {found_str}.

La Svizzera ha 4 lingue ufficiali – e il {missing_pct}% della popolazione svizzera parla principalmente {missing_str}. Questi potenziali clienti non possono accedere pienamente alla vostra offerta.

Offriamo una traduzione professionale e l'integrazione tecnica del vostro sito nelle 4 lingue nazionali (tedesco, francese, italiano e romancio) per un forfait di **2.500 CHF**, una tantum, senza costi nascosti.

Cosa è incluso:
• Traduzione professionale da madrelingua + controllo qualità assistito dall'IA
• Integrazione tecnica nel vostro sito esistente
• Ottimizzazione SEO per tutte le versioni linguistiche
• 30 giorni di supporto dopo la consegna

Posso inviarvi un'offerta dettagliata o proporre un appuntamento di 15 minuti?

Cordiali saluti
""",
}

LANG_POPULATION = {  # Approximate % of Swiss population
    "fr": 23, "it": 8, "de": 63, "rm": 1
}


def generate_outreach_message(
    biz_name: str,
    languages_found: list,
    languages_missing: list,
    lang: str = "de",
) -> str:
    """Generate a personalized outreach message."""
    names = LANG_NAMES.get(lang, LANG_NAMES["de"])
    template = TEMPLATES.get(lang, TEMPLATES["de"])

    found_str = ", ".join([names.get(l, l) for l in languages_found]) if languages_found else "einer Sprache"
    missing_str = " und ".join([names.get(l, l) for l in languages_missing]) if languages_missing else ""

    missing_pct = sum(LANG_POPULATION.get(l, 0) for l in languages_missing)

    subject_map = {
        "de": f"Ihre Website in allen 4 Landessprachen – {biz_name}",
        "fr": f"Votre site en 4 langues nationales – {biz_name}",
        "it": f"Il vostro sito in 4 lingue nazionali – {biz_name}",
    }

    body = template.format(
        biz_name=biz_name,
        found_str=found_str,
        missing_str=missing_str,
        missing_pct=missing_pct,
    )

    return body


def get_subject(biz_name: str, lang: str) -> str:
    subjects = {
        "de": f"Ihre Website in allen 4 Landessprachen – {biz_name}",
        "fr": f"Votre site en 4 langues nationales – {biz_name}",
        "it": f"Il vostro sito in 4 lingue nazionali – {biz_name}",
    }
    return subjects.get(lang, subjects["de"])


# ─────────────────────────────────────────────
# EMAIL
# ─────────────────────────────────────────────
async def send_email_outreach(lead) -> bool:
    """Send outreach email to a lead. Returns True on success."""
    if not lead.email:
        return False

    db = get_db()
    s = db.query(Settings).first()
    db.close()

    if not s or not s.smtp_user:
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = get_subject(lead.business_name, lead.region_lang)
        msg["From"] = s.smtp_from or s.smtp_user
        msg["To"] = lead.email

        # Plain text version
        text_body = lead.outreach_message
        # HTML version
        html_body = text_to_html(lead.outreach_message)

        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        # Send via SMTP (run in thread pool to avoid blocking)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _smtp_send, s, msg, lead.email)
        return True

    except Exception as e:
        print(f"Email error for {lead.email}: {e}")
        return False


def _smtp_send(s, msg, to_email: str):
    with smtplib.SMTP(s.smtp_host, s.smtp_port) as server:
        server.starttls()
        server.login(s.smtp_user, s.smtp_pass)
        server.sendmail(msg["From"], to_email, msg.as_string())


def text_to_html(text: str) -> str:
    """Convert plain text message to simple HTML email."""
    lines = text.split("\n")
    html_lines = []
    for line in lines:
        line = line.strip()
        # Bold for **text**
        line = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
        if line.startswith("•"):
            html_lines.append(f"<li>{line[1:].strip()}</li>")
        elif line == "":
            html_lines.append("<br>")
        else:
            html_lines.append(f"<p>{line}</p>")

    return f"""<!DOCTYPE html>
<html><body style="font-family: Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; color: #333; line-height: 1.6;">
{"".join(html_lines)}
<hr style="border: none; border-top: 2px solid #e60019; margin: 24px 0;">
<p style="color: #888; font-size: 12px;">SwissLingua | Professionelle Website-Übersetzungen</p>
</body></html>"""


# ─────────────────────────────────────────────
# CONTACT FORM (Playwright-based)
# ─────────────────────────────────────────────
async def submit_contact_form(lead) -> bool:
    """
    Try to find and fill contact form on the business website.
    Uses simple heuristics + aiohttp first, Playwright for JS-heavy sites.
    """
    if not lead.website:
        return False

    url = lead.website
    if not url.startswith("http"):
        url = "https://" + url

    try:
        # Find contact page URL
        contact_url = await find_contact_page(url)
        if not contact_url:
            return False

        # Try to submit the form
        result = await try_fill_contact_form(
            contact_url=contact_url,
            name="SwissLingua Team",
            message=lead.outreach_message,
            subject=get_subject(lead.business_name, lead.region_lang),
        )
        return result

    except Exception as e:
        print(f"Contact form error for {url}: {e}")
        return False


async def find_contact_page(base_url: str) -> Optional[str]:
    """Find the contact page URL from a website."""
    contact_paths = [
        "/contact", "/kontakt", "/contatto", "/contact-us",
        "/kontaktieren", "/kontakt.html", "/contact.html",
        "/ueber-uns/kontakt", "/about/contact",
    ]

    contact_keywords = [
        "kontakt", "contact", "contatto", "contattaci",
        "write to us", "schreiben sie", "écrivez-nous"
    ]

    async with aiohttp.ClientSession() as session:
        # First try common paths
        for path in contact_paths:
            test_url = base_url.rstrip("/") + path
            try:
                async with session.head(test_url, timeout=aiohttp.ClientTimeout(total=5),
                                        allow_redirects=True, ssl=False) as resp:
                    if resp.status == 200:
                        return test_url
            except Exception:
                continue

        # Fallback: scan homepage links
        try:
            async with session.get(base_url, timeout=aiohttp.ClientTimeout(total=8),
                                   ssl=False) as resp:
                html = await resp.text(errors="ignore")
                links = re.findall(r'href=["\']([^"\']+)["\']', html.lower())
                for link in links:
                    if any(kw in link for kw in contact_keywords):
                        if link.startswith("http"):
                            return link
                        return base_url.rstrip("/") + "/" + link.lstrip("/")
        except Exception:
            pass

    return None


async def try_fill_contact_form(
    contact_url: str, name: str, message: str, subject: str
) -> bool:
    """
    Attempt to detect and fill a contact form.
    Returns True if form was likely submitted.
    """
    try:
        # Try Playwright for full JS support
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto(contact_url, timeout=15000)
            await page.wait_for_load_state("networkidle", timeout=10000)

            # Try to fill common form fields
            filled = 0

            # Name field
            for selector in ['input[name*="name"]', 'input[placeholder*="name" i]',
                              'input[id*="name" i]', '#name', '.name input']:
                try:
                    await page.fill(selector, name, timeout=2000)
                    filled += 1
                    break
                except Exception:
                    continue

            # Email field - use a placeholder/generic since we are the sender
            for selector in ['input[type="email"]', 'input[name*="email"]',
                              'input[id*="email" i]', '#email']:
                db = get_db()
                s = db.query(Settings).first()
                db.close()
                sender_email = s.smtp_from or s.smtp_user if s else ""
                if sender_email:
                    try:
                        await page.fill(selector, sender_email, timeout=2000)
                        filled += 1
                        break
                    except Exception:
                        continue

            # Subject field
            for selector in ['input[name*="subject"]', 'input[name*="betreff"]',
                              'input[id*="subject" i]', '#subject']:
                try:
                    await page.fill(selector, subject[:100], timeout=2000)
                    filled += 1
                    break
                except Exception:
                    continue

            # Message / textarea
            for selector in ['textarea', 'textarea[name*="message"]',
                              'textarea[name*="nachricht"]', '#message', '.message textarea']:
                try:
                    await page.fill(selector, message[:1000], timeout=2000)
                    filled += 1
                    break
                except Exception:
                    continue

            if filled >= 2:
                # Found and filled at least name + message, try submit
                for selector in ['button[type="submit"]', 'input[type="submit"]',
                                  'button:has-text("send")', 'button:has-text("senden")',
                                  'button:has-text("envoyer")', 'button:has-text("invia")']:
                    try:
                        await page.click(selector, timeout=3000)
                        await page.wait_for_timeout(2000)
                        await browser.close()
                        return True
                    except Exception:
                        continue

            await browser.close()
            return False

    except ImportError:
        # Playwright not available, skip
        return False
    except Exception as e:
        print(f"Playwright error: {e}")
        return False
