# पाला Paala: frost alerts for farmers, as Hindi voice notes

Frost (*paala*) can kill a field of mustard, potato, chana or a vegetable nursery in one December night.
The fixes cost almost nothing: a light irrigation in the evening, smoke along the field edge, a cover
over the nursery. But they only work if the farmer knows **that same evening**.

Paala checks tonight's forecast for every registered field at 5 PM. If frost is likely, the farmer
gets a **Hindi voice note** on Telegram, plus text: how cold it will get, at what hour, and what to do
for their crop before 7 PM. They can also ask in Hinglish, for example *"aaj raat sarson ko paani du kya?"*,
and get an answer grounded in the live forecast.

- **Voice first**: works for farmers who don't read much. No app to install, just Telegram.
- **Live data**: Open-Meteo hourly air and soil temperature, wind and cloud for the exact field.
- **Pennies per farmer**: fully serverless, so it costs nothing when idle.

## Architecture

```
Telegram ──► API Gateway (HTTP) ──► Lambda: webhook ──► Strands Agent (Bedrock Nova Lite)
                                          │                  └─ tools: tonight_frost, crop_protection
                                          ▼
                                    DynamoDB: Farmers, Alerts
                                          ▲
EventBridge Scheduler (5 PM IST) ──► Lambda: frost_scan
                                          ├─► Open-Meteo API (free, no key)
                                          ├─► Bedrock Nova Lite (Hindi advisory)
                                          ├─► Polly "Kajal" hi-IN neural ──► S3 (mp3)
                                          └─► Telegram sendVoice + sendMessage

Amplify Hosting (React + Leaflet map) ──► Lambda: GET /risk, POST /scan-now (demo button)
All infrastructure in one SAM template.
```

| AWS piece | Job |
|---|---|
| **SAM** (open source) | The whole backend is one `template.yaml` |
| **Strands Agents** (open source) | Q&A agent with forecast and crop-remedy tools |
| **Lambda** ×3 | Telegram webhook, evening scan, dashboard API |
| **API Gateway HTTP API** | `/telegram`, `/risk`, `/scan-now`, with throttling |
| **EventBridge Scheduler** | 5 PM Asia/Kolkata every day |
| **Bedrock (Nova Lite)** | Writes the advisory in simple spoken Hindi or English |
| **Polly (Kajal, neural)** | Turns it into a Hindi or Indian-English voice note |
| **DynamoDB** | Farmers (onboarding state, field location, crop) and the alert history |
| **S3** | Voice-note archive (private, 30-day expiry), played back on the dashboard via presigned URLs |
| **Amplify Hosting** | Dashboard |

## How the frost logic works (`src/weather.py`)

For tonight, 6 PM to 8 AM, from the hourly forecast:

| Condition | Level |
|---|---|
| air ≤ 0 °C **or** soil surface ≤ 0 °C | severe |
| air ≤ 2 °C | high |
| air ≤ 4 °C | moderate |

Then it goes **one level up** if the night is both calm (mean wind < 7 km/h) and clear (mean cloud < 30%).
Clear, still nights lose heat by radiation fastest, and the ground and leaves get colder than the
2 m air temperature. That's why soil temperature counts too: a 2 °C air reading can still mean frost on the leaves.

Crop remedies live in `src/crop_advice.json`, written from IMD Agromet, ICAR-IARI and KVK advisories.

## Repo layout

```
template.yaml        SAM: tables, bucket, 3 functions, scheduler, HTTP API
src/weather.py       Open-Meteo fetch + frost_risk()
src/advisory.py      Bedrock text + Polly voice
src/telegram.py      send_message / send_voice
src/agent.py         Strands agent + tools
src/webhook.py       onboarding + Q&A
src/scan.py          evening scan
src/api.py           /risk and /scan-now
src/db.py            DynamoDB tables
tests/               frost logic + onboarding flow (no AWS needed)
web/                 Vite + React + react-leaflet dashboard
```

## Run it yourself

**You need:** an AWS account, plus [AWS CLI](https://aws.amazon.com/cli/), [SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html),
Docker (for `sam build --use-container`), Python 3.12+ and Node 20+.

1. **Bedrock:** in the `us-east-1` console, open Bedrock and send one test prompt to *Nova Lite*
   in the playground to make sure your account can call it.
2. **Bot:** in Telegram, message `@BotFather`, send `/newbot`, and copy the token.
3. **Tests:** `python -m pytest tests`
4. **Deploy** (from this folder):
   ```powershell
   sam build --use-container
   sam deploy --guided --region us-east-1 --capabilities CAPABILITY_IAM
   ```
   Enter your bot token, a random `TelegramSecret` (16+ letters, digits, `_` or `-`) and a `DemoKey`.
   `--use-container` matters on Windows and macOS because it builds Linux wheels for Lambda.
5. **Connect Telegram to the webhook.** Use the `WebhookUrl` from the deploy outputs:
   ```powershell
   curl.exe -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" -d "url=<WebhookUrl>" -d "secret_token=<TelegramSecret>"
   ```
6. **Dashboard:**
   ```powershell
   cd web; $env:VITE_API_URL="<ApiUrl>"; npm install; npm run dev
   ```
   For hosting, connect the repo in **Amplify Hosting** (it picks up `amplify.yml`) and set the
   environment variable `VITE_API_URL` to the `ApiUrl`.
7. Open your bot, send `/start`, pick a language, share a location, pick a crop. Then click
   **Run tonight's scan** on the dashboard. A voice note arrives within a minute.

**Demo tip:** frost is very local. If your own area is warm tonight, drag the location pin in
Telegram to a cold valley (Kashmir's Srinagar and Anantnag showed severe and high risk on 20 Dec 2026).
The demo button sends every farmer a note even on a safe night, so the flow always runs.

## Security notes

- The webhook rejects any request without Telegram's `secret_token` header.
- `/scan-now` needs the `DemoKey` header. All routes are throttled.
- The public `/risk` map shows farmers rounded to about 1 km, by first name only. Chat IDs are never exposed.
- Shortcuts for the hackathon: the bot token is a Lambda environment variable (Secrets Manager next),
  and the scan runs farmers one after another (fan out with SQS beyond a few hundred).

## What's next

WhatsApp Business channel · IVR helpline for feature phones with Amazon Connect · more languages
(Punjabi, Rajasthani) · partnering with Krishi Vigyan Kendras to reach farmers and check the advice.
