from elevenlabs import ElevenLabs

client = ElevenLabs(
    api_key="sk_5b7883813ac9857235b6417686c469a8f8ad28ab30a42d79",
)

client.text_to_speech.convert(
    voice_id="21m00Tcm4TlvDq8ikWAM",
    model_id="eleven_multilingual_v2",
    text="Hello! 你好! Hola! नमस्ते! Bonjour! こんにちは! مرحبا! 안녕하세요! Ciao! Cześć! Привіт! வணக்கம்!",
)
with open("test_response.ogg", "wb") as f:
    f.write(audio)
print("Файл test_response.ogg успешно создан!")