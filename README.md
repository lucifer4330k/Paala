# पाला Paala: frost alerts for farmers, as Hindi voice notes

Frost (*paala*) can kill a field of mustard, potato, chana or a vegetable nursery in one December night.
The fixes cost almost nothing: a light irrigation in the evening, smoke along the field edge, a cover
over the nursery. But they only work if the farmer knows **that same evening**.

Paala checks tonight's forecast for every registered field at 5 PM. If frost is likely, the farmer
gets a **Hindi voice note** on Telegram, plus text: how cold it will get, at what hour, and what to do
for their crop before 7 PM. They can also ask in Hinglish, for example *"aaj raat sarson ko paani du kya?"*,
and get an answer grounded in the live forecast.

- **Voice first**: works for farmers who don't read much. No app to install, just Telegram.
- **Live data**: Open-Meteo hourly air and soil temperature, wind, cloud and visibility for the exact field.
- **Pennies per farmer**: fully serverless, so it costs nothing when idle.

### Features

| Feature | How it works |
|---|---|
| **Evening frost alert** (5 PM) | Voice note plus text: how cold, at what hour, and what to do before 7 PM |
| **Ask by voice** | Send a voice message. Amazon Transcribe turns it into text, the Strands agent answers from the live forecast, and the answer comes back as text and voice |
| **Five languages** | Hindi, English, Punjabi (Gurmukhi text), Rajasthani and Bhojpuri. Polly has no Punjabi voice, so the Hindi voice reads the Punjabi words in Devanagari |
| **Crop stage** | At sign-up the farmer says when they sowed. If mustard, chana or wheat is flowering, the risk goes up one level, because frost does the most damage then |
| **Fog and cold wave** | Dense fog at dawn (visibility under 200 m between 4 and 8 AM) warns about taking produce to the mandi. A cold wave (min ≤ 4 °C) adds livestock advice for farmers who keep animals |
| **Morning follow-up** (8 AM) | "Did frost hit last night?" with yes/no buttons. The answers are counted on the dashboard as real impact |
| **Self-correcting forecast** | Every morning Paala compares last night's forecast low with what happened, and learns a temperature bias for each place (moves 30% toward each night's error, capped at ±5 °C). Tonight's risk uses the corrected temperature |
| **Weekly outlook** (Sunday 6 PM) | A short voice note naming the risky nights of the coming week |
| **Share on WhatsApp** | Each alert has a button that opens WhatsApp with the alert ready to forward to the village group |
| **Village leader list** | A sarpanch or KVK worker keeps a list of farmers without phones (`/village`, `/add Ramesh sarson`, `/remove 2`). On risky evenings they get a list of who to warn and what each person should do |

## Architecture

```
Telegram ──► API Gateway (HTTP) ──► Lambda: webhook ──► Strands Agent (Bedrock Nova Lite)
                                          │    │             └─ tools: tonight_weather, week_outlook, protection_steps
                                          │    └─(voice msg, async)─► Lambda: voice ─► S3 ─► Transcribe ─► agent ─► Polly
                                          ▼
                              DynamoDB: Farmers, Alerts, Calibration
                                          ▲
EventBridge Scheduler
  ├─ 5 PM daily   ──► Lambda: scan     ─► Open-Meteo ─► Bedrock advisory ─► Polly ─► S3 ─► Telegram (+ village lists)
  ├─ 8 AM daily   ──► Lambda: followup ─► "did frost hit?" buttons + learn forecast bias per place
  └─ 6 PM Sunday  ──► Lambda: weekly   ─► 7-night outlook voice note

Amplify Hosting (React + Leaflet map) ──► Lambda: GET /risk, GET /alerts, POST /scan-now (demo button)
All infrastructure in one SAM template.
```

| AWS piece | Job |
|---|---|
| **SAM** (open source) | The whole backend is one `template.yaml` |
| **Strands Agents** (open source) | Q&A agent with forecast and crop-remedy tools |
| **Lambda** ×6 | Telegram webhook, voice questions, evening scan, morning follow-up, weekly outlook, dashboard API |
| **API Gateway HTTP API** | `/telegram`, `/risk`, `/alerts`, `/scan-now`, with throttling |
| **EventBridge Scheduler** | 5 PM daily scan, 8 AM daily follow-up, Sunday 6 PM outlook (Asia/Kolkata) |
| **Bedrock (Nova Lite)** | Writes advisories, weekly outlooks and village lists in five languages |
| **Polly (Kajal, neural)** | Turns them into Hindi or Indian-English voice notes |
| **Transcribe** | Turns farmers' Hindi or English voice questions into text |
| **DynamoDB** | Farmers (onboarding, location, crop, sowing date, livestock, village list), alerts with feedback, and per-place forecast calibration |
| **S3** | Voice notes and voice questions (private, 30-day expiry), played back on the dashboard via presigned URLs |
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
src/scan.py          evening scan + village lists
src/followup.py      8 AM feedback question + forecast calibration
src/weekly.py        Sunday outlook
src/voice.py         voice questions via Transcribe
src/advice.py        crop remedies, crop stage, flowering adjustment
src/api.py           /risk, /alerts and /scan-now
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
   Enter your bot token, a random `TelegramSecret` (16+ letters, digits, `_` or `-`), a `DemoKey`, and
   optionally `BotUsername` (without `@`) so WhatsApp shares include a link to the bot.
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
- `/scan-now` and `/alerts` need the `DemoKey` header. `/scan-now` runs at most once every 2 minutes. All routes are throttled.
- The public `/risk` map shows only how many farmers are registered in each ~10 km area: no names, crops or field locations. Alert texts and voice notes are behind the demo key.
- Each farmer can ask 20 questions a day (typed or voice), which caps Bedrock, Transcribe and Polly spending. Set `VoiceConcurrency` once your account's Lambda limit allows, so a flood of voice notes cannot block the evening scan.
- The evening scan splits farmers into chunks of 10, each run as its own invocation. A farmer is marked when alerted, so a retried chunk or a repeated run never sends the same alert twice.
- Shortcuts for the hackathon: the bot token is a Lambda environment variable (Secrets Manager next),
  and the scan runs farmers one after another (fan out with SQS beyond a few hundred).

## What's next

- **WhatsApp Business channel and automated Hindi phone calls (Amazon Connect)** for farmers with basic
  phones. They aren't built yet because both need outside approval: Meta's business verification for
  WhatsApp, and an Indian phone number with regulatory documents for Connect. Today the share button
  and village leader lists reach people without Telegram.
- A Punjabi neural voice when Polly adds one.
- Partnering with Krishi Vigyan Kendras to onboard village leaders and check the advice.
