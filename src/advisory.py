import os

import boto3

REGION = os.environ.get("AI_REGION", "us-east-1")
MODEL = os.environ.get("MODEL_ID", "us.amazon.nova-lite-v1:0")
br = boto3.client("bedrock-runtime", region_name=REGION)
polly = boto3.client("polly", region_name=REGION)


def make_advisory(name, crop, risk, remedies, lang="hi"):
    language = "Hindi (Devanagari script)" if lang == "hi" else "English"
    if risk["level"] == "none":
        ask = "Tell them there is no frost risk tonight and no special action is needed."
    else:
        ask = f"Tell them exactly what to do before 7 PM, using these actions: {'; '.join(remedies)}."
    prompt = (f"Write a 3-sentence frost advisory in simple spoken {language} for farmer {name} "
              f"growing {crop}. Tonight's minimum temperature is about {round(risk['tmin'])}°C "
              f"around {risk['coldest_at']}; frost risk is {risk['level']}. {ask} "
              "Plain text only: no markdown, no emojis, no jargon. It will be read aloud.")
    r = br.converse(modelId=MODEL,
                    messages=[{"role": "user", "content": [{"text": prompt}]}],
                    inferenceConfig={"maxTokens": 400, "temperature": 0.3})
    return r["output"]["message"]["content"][0]["text"].strip()


def to_voice(text, lang="hi"):
    return polly.synthesize_speech(Text=text, OutputFormat="mp3", VoiceId="Kajal",
                                   Engine="neural",
                                   LanguageCode="hi-IN" if lang == "hi" else "en-IN"
                                   )["AudioStream"].read()
