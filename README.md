# Moneywise – Personal Finance Coach

<img width="961" height="1067" alt="image" src="https://github.com/user-attachments/assets/974c07f5-cde1-45cc-bb96-dcaa1b8fc3b7" />


*Junction × S-Pankki challenge: “chat with your own money”.*

**Live demo:** [money-wise-junction-2026.vercel.app](https://money-wise-junction-2026.vercel.app/#home). It works on both phones and laptops. Choose a demo customer (Aino, Mikko or Liisa) in the profile switcher.

Moneywise is a mobile-first AI personal finance coach styled for S-Pankki’s S-mobiili. It lets people ask questions about their own transactions in plain language and teaches them where their money goes, using the **three baskets**.

| Spending type (basket) | What’s in it | What the coach teaches |
|---|---|---|
| Fixed essentials (must-pay, regular) | Rent, electricity, insurance, groceries | Your baseline cost of living: budget it first |
| Irregular essentials (must-pay, irregular) | Dentist, broken washing machine, passport | Save for these monthly with a *sinking fund* |
| Everyday spending | Coffee, takeaway, taxis, subscriptions | Small purchases add up and can be an effective area to adjust |

The UI uses S-Pankki’s brand colours, taken from its public website stylesheet. Developers should read `DEVELOPER_GUIDE.md`.

## Demo video

[Watch the Moneywise project video on YouTube](https://youtu.be/KpjejMlj3NM?is=yqXxYq_BXntGYMGU).

A narrated pitch video (under 3 minutes) is produced separately. Videos are kept out of the repository (`*.mp4` is git-ignored).

## Run it

```bash
pip install -r requirements.txt
python main.py                      # http://localhost:8931
```

- **With Gemini (Google AI Studio):** get a key at https://aistudio.google.com/apikey and set `GEMINI_API_KEY` before starting. The default model is `gemini-3.8-flash` (override with `GEMINI_MODEL`).
- **With Claude:** set `ANTHROPIC_API_KEY`. Uses `claude-opus-5-5` (override with `COACH_MODEL`; set reasoning effort with `COACH_EFFORT`, default `low` for fast chat).
- **With Groq:** set `GROQ_API_KEY` (get one at https://console.groq.com/keys). Uses `openai/gpt-oss-120b` (override with `GROQ_MODEL`); if your key can't use it, the best available tool-capable model is picked automatically.
- **Several keys set:** the order is Claude, then Gemini, then Groq. Force one with `COACH_PROVIDER=claude`, `gemini`, `groq` or `offline`. All engines share the same tools, prompt and guardrails (`coach/agent.py`, `coach/gemini.py`, `coach/groq_engine.py`).
- **Without a key:** the app still works. A rule-based offline coach answers the core questions, so a live demo can never break.
- **On a phone:** run `HOST=0.0.0.0 python main.py`; it prints the address to open on a phone on the same Wi-Fi. On a phone you can also choose *Add to Home Screen* to get an app-like icon.
- **Laptop or phone:** the layout adapts. Phones get a light app bar and bottom tabs. Tablets (600 px and wider) get a wider column with four key-figure cards in a row. Screens 1024 px and wider get a dark-green sidebar (profile switcher, AI status, menu) and a multi-column dashboard.
- **Deep links** (for embedding in S-mobiili): `/#home`, `/#coach`, `/#baskets`, `/#explore`, `/#whatif`, and `/#coach?ask=How%20much%20did%20I%20spend%20on%20taxis%3F`.

### Using the official dataset

The app ships with a synthetic generator (`coach/generate.py`): three personas over about 12 months, including a PSD2-linked second bank. To use the Junction dataset:

1. Put the file in `data/`.
2. Run with `COACH_DATA=data/<file>.csv` (Parquet also works).
3. If its column names differ, extend `COLUMN_MAP` in `coach/data.py`.

Required columns are `customer_id`, `date` and `amount`. Unknown category names are mapped to baskets by keyword rules (Finnish and English).

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Deploy to Vercel

The repository is ready for Vercel's Python runtime: `main.py` exposes the FastAPI `app`, and Vercel serves `web/` from its CDN. No build step is needed.

1. Push the repository to GitHub, then go to [vercel.com/new](https://vercel.com/new) and import it. Keep the root directory and the default preset, which Vercel detects as FastAPI.
   You can also use the CLI from the project folder: `npm i -g vercel`, then `vercel` (preview) and `vercel --prod`.
2. Under **Project → Settings → Environment Variables**, add `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `GROQ_API_KEY`. `.env.example` lists the other optional settings. Without a key, the deployment runs the offline coach.
3. Deploy and open the URL. Check `/api/health`: it reports the active AI provider.

The production deployment is at **https://money-wise-junction-2026.vercel.app/#home**. Pushes to `main` redeploy it automatically when the Vercel project is linked to this repository.

Already configured:
- `vercel.json` sets a 90 s function timeout (long enough for multi-tool AI answers), excludes tests, videos and `.env` files from the function bundle, and adds security headers.
- `.vercelignore` keeps secrets and local files out of uploads.
- `.python-version` pins Python 3.12.

Things to know about serverless:
- **Re-classifications** ("my gym is a must") are saved in `/tmp` on Vercel, the only writable place. They last while a function instance is warm, but not across cold starts or between instances. For permanent storage, connect a database such as Vercel KV or Postgres.
- **Chat memory** (follow-up context) lives in instance memory as well. A cold start begins a fresh conversation.
- **Cost protection:** `/api/chat` allows 20 messages per visitor per minute (`CHAT_RATE_LIMIT`), so a public link can't drain your API credits. Set a spend limit in your Anthropic, Google or Groq console as well.

## What's inside

| Screen | What it does |
|---|---|
| **Overview** | Safe-to-spend this week with a calculation breakdown and a 7-day allowance strip (payday highlighted), key figures with 6-month sparklines, a donut of the three baskets, spender type and personal insights |
| **Coach** | Chat in Finnish, Swedish or English. The AI calls analytics tools, explains results, draws charts and suggests follow-up questions. Replies show which data was checked. |
| **Structure** | Lessons for each basket, monthly trends and user-controlled reclassification (for example, “my gym is a must for me”) |
| **Analyse** | Explore your data by period, category, merchant, weekday, bank or basket |
| **Simulate** | Model category cuts and savings destinations, and see compound growth over 1–10 years |

### How the AI is used, and why you can trust it

- The AI does not do arithmetic. Figures come from deterministic pandas functions in `coach/analytics.py`, called as tools.
- `query_spending` is a general query tool, so the coach can answer questions beyond predefined screens.
- **Transparency:** each answer is tagged with the data it checked.
- **Guardrails:** no specific investment products; distress signals point to public debt counselling resources; merchant text is treated as data, not instructions.

### Safe-to-spend method

Income since payday, minus spending to date, bills due before payday, a reserve for food and essentials, a buffer for irregular costs, and the savings goal (default 10%). What's left is spread over the days to payday. If payday falls inside the week, the days after it use the usual daily allowance.

### Open-data benchmark and PSD2 multi-bank

Spending is compared with the Finnish average from Statistics Finland’s Household Budget Survey 2022. The demo household also includes a second bank; Explore can include or exclude other banks, while safe-to-spend uses only the S-Bank account the user controls day to day.

## Demo script (3 minutes)

1. **Aino, 24 (Home):** show her safe-to-spend figure and the receipt-style calculation breakdown.
2. **Three baskets:** explore her everyday spending and spender type.
3. **Coach:** ask about taxis, spender type, safe-to-spend and a dining-out reduction; then ask in Finnish: *“Paljonko käytin Woltiin tänä vuonna?”*
4. **Baskets:** reclassify the gym as a must and watch the coach adapt.
5. **What if:** adjust restaurant spending and show compound growth.
6. **Switch to Mikko:** compare a family household with a second bank.

## How this maps to the judging criteria

- **Financial literacy:** the three-basket model, plain-language concepts (sinking fund, compound interest, safe-to-spend) and visible calculations.
- **Original AI integration:** a tool-using agent over the user’s own data, model-chosen charts and user-editable classifications.
- **Mobile UX:** 390px-first with a full laptop layout, bottom tab bar, tap-to-ask chips, dark mode, installable as a home-screen app, and a lightweight frontend with no build step.
- **Feasibility:** FastAPI + pandas, deterministic numbers, offline fallback and support for the official dataset through column mapping.
- **S-mobiili fit:** embeddable web view, deep links and stateless JSON APIs per customer.

## Quality
- **76 automated tests** (`python -m pytest -q`) cover the calculations (baskets add up, safe-to-spend arithmetic, what-if maths, recurring detection, reclassification, cache consistency), every API endpoint including input validation and rate limiting, the offline coach (English and Finnish), and the Claude and Groq tool loops (including rate-limit fallback) with mocked APIs.
- Friendly errors everywhere: bad input returns `400`/`422` with a clear message, unexpected errors are logged and return a safe `500`, and the UI shows a retry card instead of breaking.
- Limits: chat messages are capped at 1,000 characters, AI calls time out after 45 s, conversation memory is bounded, and the send button is locked while an answer is pending.
- Health check: `GET /api/health`.

## Project layout

```
main.py               FastAPI server and API (also the Vercel entry point)
coach/generate.py     synthetic S-Bank-like transactions (3 personas, PSD2 account)
coach/data.py         loader and column mapping for the official dataset
coach/analytics.py    baskets, safe-to-spend, what-if, persona, benchmarks, queries
coach/benchmarks.py   Statistics Finland reference data
coach/agent.py        AI tools, prompt, provider selection, Claude loop, offline fallback
coach/gemini.py       Gemini engine
coach/groq_engine.py  Groq engine
web/                  UI (index.html, app.js, charts.js, style.css, manifest, icon)
tests/                pytest suite (analytics, API, Claude and Groq loops)
vercel.json           Vercel function settings and security headers
```
