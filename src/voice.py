"""Voice question: Telegram voice note -> Amazon Transcribe -> Strands agent -> text + Polly voice reply."""
import json
import os
import time
import uuid

import boto3

import db
import telegram as tg
from advisory import to_voice

s3 = boto3.client("s3")
transcribe = boto3.client("transcribe")
SORRY = {"en": "Sorry, I couldn't hear that clearly. Please try again or type your question.",
         "pa": "ਮਾਫ਼ ਕਰਨਾ, ਸਾਫ਼ ਸੁਣਾਈ ਨਹੀਂ ਦਿੱਤਾ। ਦੁਬਾਰਾ ਬੋਲੋ ਜਾਂ ਲਿਖ ਕੇ ਪੁੱਛੋ।"}
SORRY_HI = "माफ़ कीजिए, साफ़ सुनाई नहीं दिया। दोबारा बोलें या लिखकर पूछें।"


def handler(event, _ctx):
    chat_id = event["chat_id"]
    farmer = db.farmers.get_item(Key={"chat_id": chat_id}).get("Item")
    if not farmer or farmer.get("step") != "done":
        return
    lang, bucket = farmer.get("lang", "hi"), os.environ["AUDIO_BUCKET"]
    question = transcribe_voice(event["file_id"], bucket, "en-IN" if lang == "en" else "hi-IN")
    if not question:
        tg.send_message(chat_id, SORRY.get(lang, SORRY_HI))
        return
    from agent import ask
    answer = ask(farmer, question[:500])
    tg.send_message(chat_id, f"🗣️ “{question}”\n\n{answer}")
    tg.send_voice(chat_id, to_voice(answer, lang))


def transcribe_voice(file_id, bucket, language):
    audio = tg.download(file_id)
    if not audio:
        return ""
    job = f"paala-{uuid.uuid4().hex}"
    s3.put_object(Bucket=bucket, Key=f"voice-in/{job}.ogg", Body=audio)
    # shortcut: batch Transcribe adds ~10-20 s; streaming Transcribe would answer faster
    transcribe.start_transcription_job(
        TranscriptionJobName=job, Media={"MediaFileUri": f"s3://{bucket}/voice-in/{job}.ogg"}, MediaFormat="ogg",
        LanguageCode=language, OutputBucketName=bucket, OutputKey=f"transcripts/{job}.json")
    for _ in range(50):
        status = transcribe.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]["TranscriptionJobStatus"]
        if status in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)
    if status != "COMPLETED":
        return ""
    result = json.load(s3.get_object(Bucket=bucket, Key=f"transcripts/{job}.json")["Body"])
    return result["results"]["transcripts"][0]["transcript"].strip()
