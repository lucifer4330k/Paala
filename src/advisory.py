import os

import boto3

from advice import remedies

REGION = os.environ.get("AI_REGION", "us-east-1")
MODEL = os.environ.get("MODEL_ID", "us.amazon.nova-lite-v1:0")
br = boto3.client("bedrock-runtime", region_name=REGION)
polly = boto3.client("polly", region_name=REGION)

# code -> (how to ask the model, Polly language for the Kajal voice)
LANGS = {
    "hi": ("Hindi in Devanagari script", "hi-IN"),
    "en": ("simple Indian English", "en-IN"),
    "pa": ("Punjabi in Gurmukhi script", "hi-IN"),
    "raj": ("Rajasthani (Marwari) in Devanagari script", "hi-IN"),
    "bho": ("Bhojpuri in Devanagari script", "hi-IN"),
}
PLAIN = "Plain text only: no markdown, no emojis, no jargon. It will be read aloud."


def lang_name(lang):
    return LANGS.get(lang, LANGS["hi"])[0]


def _ask(prompt, max_tokens=400):
    r = br.converse(modelId=MODEL,
                    messages=[{"role": "user", "content": [{"text": prompt}]}],
                    inferenceConfig={"maxTokens": max_tokens, "temperature": 0.3})
    return r["output"]["message"]["content"][0]["text"].strip()


def make_advisory(farmer, risk, hz, lang="hi"):
    crop = farmer.get("crop", "default")
    facts = [f"Tonight's minimum temperature is about {round(risk['tmin'])}°C around {risk['coldest_at']}; "
             f"frost risk is {risk['level']}."]
    if risk["level"] == "none":
        facts.append("There is no frost risk tonight, so no field protection is needed.")
    else:
        facts.append(f"Say exactly what to do for the crop before 7 PM, using: {'; '.join(remedies(crop))}.")
    if risk.get("flowering"):
        facts.append("The crop is flowering, when frost does the most damage, so stress acting tonight.")
    livestock = hz["cold_wave"] and farmer.get("livestock")
    if livestock:
        facts.append(f"It is a cold wave night; also protect the animals: {'; '.join(remedies('livestock'))}.")
    if hz["fog"]:
        facts.append(f"Dense fog is expected around {hz['fog_at']} (visibility about {hz['visibility_m']} m); "
                     f"warn about taking produce to the mandi at dawn: {'; '.join(remedies('fog'))}.")
    n = 3 + bool(livestock) + bool(hz["fog"])
    return _ask(f"Write a {n}-sentence weather advisory in simple spoken {lang_name(lang)} for farmer "
                f"{farmer.get('name', '')} growing {crop}. {' '.join(facts)} {PLAIN}")


def make_weekly(farmer, nights, lang="hi"):
    """nights: [(weekday, level, tmin)] for the next 7 nights."""
    lines = "; ".join(f"{d}: {lvl}, min {round(t)}°C" for d, lvl, t in nights)
    risky = any(lvl != "none" for _, lvl, _ in nights)
    return _ask(f"Write a 3-4 sentence spoken weekly frost outlook in simple {lang_name(lang)} for farmer "
                f"{farmer.get('name', '')} growing {farmer.get('crop', 'rabi crops')}. Nights this week: {lines}. "
                + ("Name the risky nights by weekday and say to be ready to irrigate lightly on those evenings. "
                   if risky else "Say no frost is expected this week. ") + PLAIN)


def make_village_list(leader, members, risk, hz, lang="hi"):
    people = "; ".join(f"{m['name']} ({m['crop']}: {remedies(m['crop'])[0]})" for m in members)
    return _ask(f"Village leader {leader.get('name', '')} must warn these farmers tonight. Frost risk "
                f"{risk['level']}, minimum {round(risk['tmin'])}°C at {risk['coldest_at']}"
                + (", dense fog at dawn" if hz["fog"] else "") + f". Farmers: {people}. "
                f"Write in simple {lang_name(lang)} a numbered list, one short line per farmer with their name "
                "and the one thing to do tonight. Plain text, no markdown.", 1200)


def to_voice(text, lang="hi"):
    if lang == "pa":  # Polly has no Punjabi voice: the Hindi voice reads the same Punjabi words in Devanagari
        text = _ask("Transliterate this Punjabi text from Gurmukhi to Devanagari script, keeping the Punjabi "
                    f"words. Output only the transliteration.\n\n{text}", 800)
    return polly.synthesize_speech(Text=text[:2900], OutputFormat="mp3", VoiceId="Kajal", Engine="neural",
                                   LanguageCode=LANGS.get(lang, LANGS["hi"])[1])["AudioStream"].read()
