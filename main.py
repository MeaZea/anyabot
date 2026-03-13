import threading
import re
import datetime
import json
import os
import base64
import pytz
import random
import requests
import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from openai import OpenAI
from pydub import AudioSegment
from telegram.helpers import escape_markdown
from langdetect import detect

SAVE_DIRECTORY = "uploaded_images/"

# Создаём папку, если она ещё не существует
if not os.path.exists(SAVE_DIRECTORY):
    os.makedirs(SAVE_DIRECTORY)

# Инициализация OpenAI
client = OpenAI(
    api_key="pza_2cy04OxHy-7RqWwQCaxfjhN8FnHn7TUd",
    base_url="https://api.polza.ai/v1"
)

# Администраторский ID
your_telegram_id = 1376428039

# 🔹 Файлы логов
REQUEST_LOG_FILE = "request_logs.json"
CONTEXT_LOG_FILE = "context_logs.json"
IMAGE_REQUEST_LOG_FILE = "image_request_logs.json"
CONVERSATION_LOG_FILE = "conversation_logs.txt"
UPLOADED_IMAGE_LOG_FILE = "uploaded_images.json"
TEXT_REQUESTS_LOG_FILE = "text_requests_logs.json"
VOICE_REQUESTS_LOG_FILE = "voice_requests_logs.json"
IMAGE_ANALYSIS_LOG_FILE = "image_analysis_logs.json"

# 🔹 Функция для проверки и создания пустых JSON-файлов, если они отсутствуют
def ensure_json_file(file_path):
    """Создает пустой JSON-файл, если он не существует или пуст."""
    if not os.path.exists(file_path) or os.stat(file_path).st_size == 0:
        with open(file_path, "w", encoding="utf-8") as file:
            json.dump({}, file, indent=4, ensure_ascii=False)

# 🔹 Гарантируем, что JSON-файлы существуют перед загрузкой данных
ensure_json_file(REQUEST_LOG_FILE)
ensure_json_file(CONTEXT_LOG_FILE)
ensure_json_file(IMAGE_REQUEST_LOG_FILE)
ensure_json_file(UPLOADED_IMAGE_LOG_FILE)
ensure_json_file(TEXT_REQUESTS_LOG_FILE)
ensure_json_file(VOICE_REQUESTS_LOG_FILE)
ensure_json_file(IMAGE_ANALYSIS_LOG_FILE)


# 🔹 Функции загрузки данных из JSON
def load_analysis_requests():
    if os.path.exists(IMAGE_ANALYSIS_LOG_FILE):
        with open(IMAGE_ANALYSIS_LOG_FILE, "r", encoding="utf-8") as file:
            try:
                data = file.read().strip()
                return json.loads(data) if data else {}  # Проверяем, пуст ли файл
            except json.JSONDecodeError:
                return {}  # Если ошибка декодирования, возвращаем пустой словарь
    return {}

def load_logs(file_name):
    if os.path.exists(file_name):
        with open(file_name, "r", encoding="utf-8") as file:
            try:
                data = file.read().strip()
                return json.loads(data) if data else {}  # Проверка на пустой файл
            except json.JSONDecodeError:
                return {}  # Если поврежден, возвращаем пустой словарь
    return {}

# 🔹 Загружаем данные после проверки файлов
user_requests = load_logs(REQUEST_LOG_FILE)
image_requests = load_logs(IMAGE_REQUEST_LOG_FILE)
analysis_requests = load_analysis_requests()

ELEVENLABS_API_KEY = "sk_a877d30df23b9a20dc19c4eddb076f7cd75be778c2b1bdb8"
VOICE_ID = "tbHQnmzxyjC4CcpSnkRM"
TTS_URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/stream?optimize_streaming_latency=3"
GOOGLE_API_KEY = "AIzaSyA6nh02HvsjHXrYnytXDLM_mnKA8JS2lNg"
GOOGLE_CX = "d7672bc44d92247fb"
AI_STYLE_SETTINGS = {
    "temperature": 0.55,  # Контролирует креативность (0.55 — баланс естественности и предсказуемости)
    "top_p": 0.85,  # Округляет речь (0.85 — плавные формулировки)
    "presence_penalty": 0.3,  # Снижает повторение одних и тех же идей
    "frequency_penalty": 0.2,  # Делает речь более утонченной (0.2 — избегает повторов)
    "stability": 0.35,  # (Для голоса) Убирает "роботизированность" (0.35 — более живой голос)
    "similarity_boost": 0.7  # (Для голоса) Подстраивается под актёрскую манеру Ани
}

# Устанавливаем таймзону для Таиланда (GMT+7)
THAILAND_TZ = pytz.timezone("Asia/Bangkok")
AUDIO_SAVE_PATH = "audio_responses"
if not os.path.exists(AUDIO_SAVE_PATH):
    os.makedirs(AUDIO_SAVE_PATH)

# Логи пользователей
voice_requests = {} # количество голосовых запросов каждого пользователя
image_requests = {} # количество запросов на генерацию изображений
user_contexts = {} # история переписки пользователя с ботом (контекст общения). Для поддержки непрерывного диалога при генерации ответов GPT.
user_gender = {}  # информация о поле пользователя в формате {"user_id": "female" / "male"}
blocked_users = set [(1087968824, 1798216284)] #список (множество) заблокированных пользователей

# Файл для логирования голосовых запросов
VOICE_REQUESTS_LOG_FILE = "voice_requests_logs.json"
log_queue = asyncio.Queue()
image_log_queue = asyncio.Queue()

# Проверяем, существует ли файл логов. Если нет — создаём пустой файл
if not os.path.exists(UPLOADED_IMAGE_LOG_FILE):
    with open(UPLOADED_IMAGE_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump({}, file, indent=4, ensure_ascii=False)

# Функция сохранения контекста в файл
def save_contexts():
    with open(CONTEXT_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(user_contexts, file, indent=4, ensure_ascii=False)

async def log_image_request(user_id, prompt, image_url):
    """Фоновая запись логов генерации изображений."""
    timestamp = datetime.datetime.now().isoformat()
    log_entry = {"timestamp": timestamp, "user_id": user_id, "prompt": prompt, "image_url": image_url}

    # Проверяем, существует ли файл логов
    if not os.path.exists(IMAGE_REQUEST_LOG_FILE):
        with open(IMAGE_REQUEST_LOG_FILE, "w", encoding="utf-8") as file:
            json.dump([], file, indent=4, ensure_ascii=False)

    await image_log_queue.put(log_entry)

async def image_log_writer():
    """Фоновый процесс для записи логов изображений."""
    while True:
        log_entry = await image_log_queue.get()

        # Читаем текущий лог
        try:
            with open(IMAGE_REQUEST_LOG_FILE, "r", encoding="utf-8") as file:
                logs = json.load(file)
        except json.JSONDecodeError:
            logs = []  # Если файл пуст или повреждён

        logs.append(log_entry)

        # Записываем обновлённый лог
        with open(IMAGE_REQUEST_LOG_FILE, "w", encoding="utf-8") as file:
            json.dump(logs, file, indent=4, ensure_ascii=False)

        image_log_queue.task_done()

# 🔥 Запускаем фоновый процесс логирования изображений
def start_image_log_background():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(image_log_writer())

threading.Thread(target=start_image_log_background, daemon=True).start()

async def log_voice_request(user_id):
    """Фоновая запись логов голосовых запросов."""
    timestamp = datetime.datetime.now().isoformat()
    log_entry = {"timestamp": timestamp, "user_id": user_id}

    await log_queue.put(log_entry)

async def log_writer():
    """Фоновый процесс для записи логов."""
    while True:
        log_entry = await log_queue.get()
        with open(VOICE_REQUESTS_LOG_FILE, "a", encoding="utf-8") as file:
            file.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        log_queue.task_done()

def start_background_loop():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(log_writer())

threading.Thread(target=start_background_loop, daemon=True).start()

# Загружаем историю голосовых запросов

def load_voice_requests():
    if os.path.exists(VOICE_REQUESTS_LOG_FILE):
        with open(VOICE_REQUESTS_LOG_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    return {}

def save_voice_requests():
    with open(VOICE_REQUESTS_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(voice_requests, file, indent=4, ensure_ascii=False)

# 📌 Добавь загрузку логов перед использованием:
voice_requests = load_voice_requests()

text_requests = {}

def load_text_requests():
    if os.path.exists(TEXT_REQUESTS_LOG_FILE):
        with open(TEXT_REQUESTS_LOG_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    return {}

def save_text_requests():
    with open(TEXT_REQUESTS_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(text_requests, file, indent=4, ensure_ascii=False)

# Загружаем логи при старте
text_requests = load_text_requests()

def clean_gpt_response(response: str) -> str:
    """Удаляет ненужные вводные фразы и делает речь более естественной и утончённой."""
    unnecessary_phrases = {
        "ru": [
            "Как искусственный интеллект,",
            "Я – виртуальный помощник,",
            "У меня нет личных мнений,",
            "Я не имею доступа к реальному времени,",
            "Я могу предоставить информацию,",
            "Я могу помочь с этим,",
            "Я – языковая модель,",
            "Я не обладаю личным опытом,",
            "Я не могу предсказать будущее,"
        ],
        "en": [
            "As an AI language model,",
            "I am an AI assistant,",
            "I don’t have personal opinions,",
            "I do not have real-time access,",
            "I can provide information,",
            "I can help with that,",
            "I am a language model,",
            "I do not have personal experience,",
            "I cannot predict the future,"
        ],
        "es": [
            "Como modelo de inteligencia artificial,",
            "Soy un asistente de inteligencia artificial,",
            "No tengo opiniones personales,",
            "No tengo acceso en tiempo real,",
            "Puedo proporcionar información,",
            "Puedo ayudar con eso,",
            "Soy un modelo de lenguaje,",
            "No tengo experiencia personal,",
            "No puedo predecir el futuro,"
        ],
        "fr": [
            "En tant que modèle d'intelligence artificielle,",
            "Je suis un assistant IAh,",
            "Je n’ai pas d’opinions personnelles,",
            "Je n’ai pas accès aux informations en temps réel,",
            "Je peux fournir des informations,",
            "Je peux aider avec cela,",
            "Je suis un modèle linguistique,",
            "Je n’ai pas d’expérience personnelle,",
            "Je ne peux pas prédire l’avenir,"
        ],
        "de": [
            "Als KI-Sprachmodell,",
            "Ich bin ein KI-Assistent,",
            "Ich habe keine persönlichen Meinungen,",
            "Ich habe keinen Echtzeit-Zugriff,",
            "Ich kann Informationen bereitstellen,",
            "Ich kann dabei helfen,",
            "Ich bin ein Sprachmodell,",
            "Ich habe keine persönliche Erfahrung,",
            "Ich kann die Zukunft nicht vorhersagen,"
        ]
    }

    for phrase in unnecessary_phrases:
        if response.startswith(phrase):
            response = response[len(phrase):].strip()

    return response

def detect_gender(user_message: str, user_id: str):
    """Определяет пол пользователя на основе его сообщения."""
    male_phrases = ["я мужчина", "я парень", "я мальчик", "я мужского пола"]
    female_phrases = ["я женщина", "я девушка", "я девочка", "я женского пола"]

    message_lower = user_message.lower()

    if any(phrase in message_lower for phrase in male_phrases):
        user_gender[user_id] = "male"
        return "Поняла, буду учитывать."
    elif any(phrase in message_lower for phrase in female_phrases):
        user_gender[user_id] = "female"
        return "Хорошо, учту."
    return None  # Если ничего не найдено, ничего не делать

def enforce_feminine_speech(response: str) -> str:
    """Исправляет текст, чтобы бот всегда говорил в женском роде, но не менял обращения к пользователю."""

    try:
        lang = detect(response)
    except:
        lang = "en"  # По умолчанию английский

    feminine_replacements = {
        "ru": [
            (r"\bя был\b", "я была"),
            (r"\bя рад\b", "я рада"),
            (r"\bя готов\b", "я готова"),
            (r"\bя уверен\b", "я уверена"),
            (r"\bя эксперт\b", "я экспертка"),
            (r"\bя профессионал\b", "я профессионалка"),
            (r"\bя автор\b", "я авторка"),
            (r"\bя сказал\b", "я сказала"),
            (r"\bя подумал\b", "я подумала"),
            (r"\bя мог\b", "я могла"),
            (r"\bмой\b", "моя"),
            (r"\bон\b", "она"),
            (r"\bему\b", "ей"),
            (r"\bего\b", "её"),
        ],
        "en": [
            (r"\bI was\b", "I was (female)"),
            (r"\bI'm happy\b", "I'm happy (female)"),
            (r"\bI'm ready\b", "I'm ready (female)"),
            (r"\bI said\b", "I said (female)"),
        ],
        "fr": [
            (r"\bje suis heureux\b", "je suis heureuse"),
            (r"\bje suis prêt\b", "je suis prête"),
            (r"\bmon\b", "ma"),
        ],
        "es": [
            (r"\bestoy contento\b", "estoy contenta"),
            (r"\bsoy listo\b", "soy lista"),
            (r"\bsoy experto\b", "soy experta"),
            (r"\bmi\b", "mi (femenino)"),
        ],
        "de": [
            (r"\bich bin bereit\b", "ich bin bereit (feminin)"),
            (r"\bmein\b", "meine"),
        ],
        "it": [
            (r"\bsono contento\b", "sono contenta"),
            (r"\bsono pronto\b", "sono pronta"),
        ],
        "th": [
            (r"\bครับ\b", "ค่ะ"),  # Меняем мужской суффикс на женский
        ],
        "zh-cn": [
            (r"\b他\b", "她"),  # Используем женское местоимение
        ],
    }

    # Применяем замену для выбранного языка
    if lang in feminine_replacements:
        for pattern, replacement in feminine_replacements[lang]:
            response = re.sub(pattern, replacement, response)

    return response

def stylize_for_voice(text: str) -> str:
    """Превращает текст в плавный, выразительный и загадочный стиль Anya Taylor-Joy перед генерацией голоса."""

    # 🔹 Определяем язык текста
    try:
        lang = detect(text)
    except:
        lang = "en"  # По умолчанию английский

    # 🔹 Вариации вводных и завершающих фраз для разных языков
    intros = {
        "en": [
            "Ah... such an interesting thought.",
            "Let’s drift into this...",
            "Imagine this, like a scene from a dream...",
            "Let’s take a moment, just to feel it...",
            "Softly, gently, let’s step into this idea..."
        ],
        "ru": [
            "Ах... какая интересная мысль.",
            "Давай представим это...",
            "Погрузимся в эту идею, словно в сон...",
            "Остановимся на мгновение, чтобы почувствовать...",
            "Мягко, плавно, окунёмся в это размышление..."
        ],
        "es": [
            "Ah... qué pensamiento tan interesante.",
            "Dejémonos llevar por esto...",
            "Imagina esto, como una escena de un sueño...",
            "Tomemos un momento para sentirlo...",
            "Suavemente, con delicadeza, entremos en esta idea..."
        ],
        "fr": [
            "Ah... quelle pensée fascinante.",
            "Plongeons doucement dans cette idée...",
            "Imagine cela, comme une scène d’un rêve...",
            "Prenons un instant, juste pour le ressentir...",
            "Doucement, délicatement, pénétrons cette réflexion..."
        ],
        "de": [
            "Ah... was für ein faszinierender Gedanke.",
            "Lass uns in diese Idee eintauchen...",
            "Stell dir das vor, wie eine Szene aus einem Traum...",
            "Nehmen wir uns einen Moment, um das zu fühlen...",
            "Sanft, fließend, betreten wir dieses Gedankenbild..."
        ],
        "it": [
            "Ah... che pensiero interessante.",
            "Lasciamoci trasportare da questa idea...",
            "Immagina questo, come una scena di un sogno...",
            "Prendiamo un momento, solo per sentirlo...",
            "Dolcemente, delicatamente, entriamo in questa riflessione..."
        ],
        "th": [
            "อา... ช่างเป็นความคิดที่น่าสนใจจริงๆ...",
            "ลองจินตนาการถึงสิ่งนี้...",
            "เหมือนฉากในความฝัน...",
            "ใช้เวลาสักครู่เพื่อสัมผัสสิ่งนี้...",
            "ค่อยๆ เบาๆ ก้าวเข้าสู่แนวคิดนี้..."
        ],
        "zh-cn": [
            "啊... 多么有趣的想法。",
            "让我们沉浸在这个想法中...",
            "想象一下，就像梦中的一幕...",
            "让我们花点时间，去感受它...",
            "轻柔地，缓缓地，我们步入这个思考..."
        ]
    }

    outros = {
        "en": [
            "Quite something to ponder, isn’t it?",
            "A thought... lingering in the air.",
            "Almost poetic, don’t you think?",
            "It’s like a whisper, lost in time.",
            "Like an unspoken melody, waiting to be heard..."
        ],
        "ru": [
            "Есть о чём задуматься, не так ли?",
            "Мысль... парит в воздухе.",
            "Почти поэтично, согласись?",
            "Словно шёпот, потерянный во времени.",
            "Как несказанная мелодия, ожидающая, чтобы её услышали..."
        ],
        "es": [
            "Algo en lo que pensar, ¿no crees?",
            "Un pensamiento... flotando en el aire.",
            "Casi poético, ¿no te parece?",
            "Es como un susurro, perdido en el tiempo.",
            "Como una melodía no dicha, esperando ser escuchada..."
        ],
        "fr": [
            "Quelque chose à méditer, n’est-ce pas?",
            "Une pensée... suspendue dans l’air.",
            "Presque poétique, tu ne trouves pas?",
            "Comme un murmure, perdu dans le temps.",
            "Comme une mélodie inédite, attendant d’être entendue..."
        ],
        "de": [
            "Etwas zum Nachdenken, nicht wahr?",
            "Ein Gedanke... schwebt in der Luft.",
            "Fast poetisch, findest du nicht?",
            "Es ist wie ein Flüstern, verloren in der Zeit.",
            "Wie eine ungesagte Melodie, die darauf wartet, gehört zu werden..."
        ],
        "it": [
            "Qualcosa su cui riflettere, non credi?",
            "Un pensiero... sospeso nell'aria.",
            "Quasi poetico, non trovi?",
            "È come un sussurro, perso nel tempo.",
            "Come una melodia non detta, in attesa di essere ascoltata..."
        ],
        "th": [
            "น่าคิดใช่ไหม?",
            "ความคิด... ล่องลอยอยู่ในอากาศ.",
            "แทบจะเป็นบทกวีเลยนะ คุณว่าไหม?",
            "เหมือนเสียงกระซิบที่หายไปตามกาลเวลา.",
            "เหมือนท่วงทำนองที่ไม่เคยถูกขับร้อง, รอคอยให้ได้ยิน..."
        ],
        "zh-cn": [
            "值得思考，不是吗？",
            "一个想法... 在空气中飘荡。",
            "几乎像诗歌，你不觉得吗？",
            "像一声轻语，消失在时间里。",
            "像一首未曾诉说的旋律，等待被聆听..."
        ]
    }

    # 🔹 Добавляем паузы для глубины звучания
    text = text.replace(".", "...").replace("!", "…!").replace("?", "...?")

    # 🔹 Если текст короткий, добавляем вводные или завершающие фразы
    if len(text.split()) < 12:
        if random.choice([True, False]):
            text = f"{random.choice(intros.get(lang, intros['en']))} {text}"
        else:
            text = f"{text} {random.choice(outros.get(lang, outros['en']))}"

    return text

# Функция Google-search
def google_search(query):
    """Выполняет поиск в Google и возвращает результаты с названием сайта"""
    search_url = "https://www.googleapis.com/customsearch/v1"
    params = {
        "q": query,
        "key": GOOGLE_API_KEY,
        "cx": GOOGLE_CX,
        "num": 3  # Количество результатов
    }
    response = requests.get(search_url, params=params)
    if response.status_code == 200:
        results = response.json().get("items", [])
        if not results:
            return ["❌ Ничего не нашлось."]
        # Добавляем название сайта
        return [f"🔹 *{item['title']}* \n🌍 {item['displayLink']} \n🔗 {item['link']}" for item in results]
    else:
        return [f"❌ Google Search API error: {response.text}\n"
                f"❌ Ошибка Google Search API: {response.text}"]

def save_logs(file_name, data):
    with open(file_name, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

# Логирование разговоров в текстовый файл
def log_conversation(user_id, user_message, bot_reply):
    with open(CONVERSATION_LOG_FILE, "a", encoding="utf-8") as file:
        timestamp = datetime.datetime.now().isoformat()
        log_entry = f"[{timestamp}] User ID: {user_id}\nUser: {user_message}\nBot: {bot_reply}\n\n"
        file.write(log_entry)

def ensure_user_folder(user_id):
    # Создаём путь для папки пользователя
    user_folder = os.path.join(SAVE_DIRECTORY, str(user_id))
    # Проверяем, существует ли папка, и создаём её, если нет
    if not os.path.exists(user_folder):
        os.makedirs(user_folder)
    return user_folder

    # Добавляем запись для текущего пользователя
    timestamp = datetime.datetime.now().isoformat()
    if user_id not in logs:
        logs[user_id] = []
    logs[user_id].append({"timestamp": timestamp, "file_path": file_path})

    # Сохраняем обновлённые логи
    with open(UPLOADED_IMAGE_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(logs, file, indent=4, ensure_ascii=False)

# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    welcome_message = (
        "\n\n"
        "🎩 *Hello! I'm your smart assistant!* 🤖\n\n"
        "I can:\n\n"
        "📜 *Text requests*\n"
        "   ┗ Answer questions and hold conversations.\n"
        "   ┗ Limit: *15 requests per day*.\n\n"
        "🎤 *Voice messages*\n"
        "   ┗ Recognize speech and reply.\n"
        "   ┗ Limit: *15 requests per day*.\n\n"
        "🖼️ *Image generation*\n"
        "   ┗ Create images based on your description.\n"
        "   ┗ Limit: *15 requests per day*.\n\n"
        "📷 *Image analysis*\n"
        "   ┗ Recognize the content of images and provide a description.\n\n"
        "   ┗ Limit: *15 requests per day*.\n\n"
        "🔍 *Google search*\n"
        "   ┗ If I can't answer, I will find information on Google.\n\n"
        "📢 *Voice responses*\n"
        "   ┗ Read text aloud.\n\n"
        "⚡ *Important points:*\n"
        "✅ Limits reset *every day at midnight Thailand time (GMT+7)*.\n\n"
        "📝 *Commands:*\n"
        "   `/start` — Start working.\n"
        "   `/search <query>` — Google search.\n"
        "   `/image <description>` — Image generation.\n"
        " `/s` — read written text out of your voice — 1 request per day.\n"
        "   🎙 Just send a voice message, and I will recognize it!\n\n"
        "🚀 *Let's start! Just write something to me!*\n\n"
        "🎩 *Привет! Я ваш умный ассистент!* 🤖\n\n"
        "Я умею:\n\n"
        "📜 *Текстовые запросы*\n"
        "   ┗ Отвечаю на вопросы и поддерживаю беседы.\n"
        "   ┗ Ограничение: *15 запросов в день*.\n\n"
        "🎤 *Голосовые сообщения*\n"
        "   ┗ Распознаю речь и отвечаю.\n"
        "   ┗ Ограничение: *15 запроса в день*.\n\n"
        "🖼️ *Генерация изображений*\n"
        "   ┗ Создаю картинки по вашему описанию.\n"
        "   ┗ Ограничение: *15 запроса в день*.\n\n"
        "📷 *Анализ изображений*\n"
        "   ┗ Распознаю содержимое изображений и даю описание.\n\n"
        "   ┗ Ограничение: *15 запроса в день*.\n\n"
        "🔍 *Поиск в Google*\n"
        "   ┗ Если не могу ответить, найду информацию в Google.\n\n"
        "📢 *Озвучивание ответов*\n"
        "   ┗ Читаю текст голосом*\n\n"
        "   ┗ Ограничение: *15 запроса в день*.\n\n"
        "⚡ *Важные моменты:*\n"
        "✅ Лимиты сбрасываются *ежедневно в полночь по тайскому времени (GMT+7)*.\n\n"
        "📝 *Команды:*\n"
        "   `/start` — Начать работу.\n"
        "   `/search <запрос>` — Поиск в Google.\n"
        "   `/image <описание>` — Генерация изображения.\n"
        "   `/s` — озвучить голосом написанный текст — 4 запрос в день.\n"
        "   🎙 Просто отправьте голосовое сообщение, и я его распознаю!\n\n"
        "🚀 *Начнём? Просто напишите мне что-нибудь!*\n\n"

    )

    escaped_welcome_message = escape_markdown(welcome_message, version=2)
    await update.message.reply_text(escaped_welcome_message, parse_mode="MarkdownV2")

# 🔹 Логирование анализа изображений (добавляем новый лог)
IMAGE_ANALYSIS_LOG_FILE = "image_analysis_logs.json"

analysis_requests = {}

def save_analysis_requests():
    with open(IMAGE_ANALYSIS_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(analysis_requests, file, indent=4, ensure_ascii=False)

def log_uploaded_image(user_id, file_path):
    # Загружаем существующие логи
    if os.path.exists(UPLOADED_IMAGE_LOG_FILE):
        with open(UPLOADED_IMAGE_LOG_FILE, "r", encoding="utf-8") as file:
            logs = json.load(file)
    else:
        logs = {}

    # Добавляем запись для текущего пользователя
    timestamp = datetime.datetime.now().isoformat()
    if user_id not in logs:
        logs[user_id] = []
    logs[user_id].append({"timestamp": timestamp, "file_path": file_path})

    # Сохраняем обновлённые логи
    with open(UPLOADED_IMAGE_LOG_FILE, "w", encoding="utf-8") as file:
        json.dump(logs, file, indent=4, ensure_ascii=False)

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.effective_user.id)
    if user_id in blocked_users:
        return
    print(f"👂 Получено голосовое сообщение от {user_id}")

    # защита от длинных аудио
    MAX_VOICE_SECONDS = 30
    if update.message.voice.duration > MAX_VOICE_SECONDS:
        await update.message.reply_text("Voice too long. Max 30 seconds.")
        return

    voice = await update.message.voice.get_file()
    file_path = f"{user_id}.ogg"
    wav_path = f"{user_id}.wav"

    await voice.download_to_drive(file_path)
    print(f"✅ Файл загружен: {file_path}")

    import time

    try:
        start_time = time.time()

        audio = AudioSegment.from_file(file_path, format="ogg")
        audio.export(wav_path, format="wav", codec="pcm_s16le")

        file_size = os.path.getsize(wav_path) / 1024  # Размер в KB
        elapsed_time = round(time.time() - start_time, 2)  # Время выполнения

        os.remove(file_path)

        print(f"✅ Конвертация в WAV успешна: {wav_path} ({file_size:.2f} KB, {elapsed_time} сек.)")
    except Exception as e:
        print(f"❌ Ошибка конвертации OGG -> WAV: {e}")
        await update.message.reply_text(f"❌ Voice message processing error: {e}\n"
                                        f"❌ Ошибка обработки голосового сообщения: {e}")
        return

    # 🎤 Распознаем речь через OpenAI Whisper
    try:
        with open(wav_path, "rb") as audio_file:
            transcript = client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                response_format="text"
            )
        os.remove(wav_path)  # Удаляем .wav файл после обработки
        user_message = transcript.strip()
        print(f"📝 Распознанный текст: {user_message}")
    except Exception as e:
        print(f"❌ Speech recognition error: {e}\n❌ Ошибка распознавания речи: {e}")
        await update.message.reply_text(
            f"❌ Speech recognition error: {e}\n"
            f"❌ Ошибка распознавания речи: {e}"
        )
        return

    # 🔹 Проверяем, существует ли контекст для пользователя
    if user_id not in user_contexts:
        user_contexts[user_id] = []

    # 🔹 Добавляем в контекст пользователя его голосовое сообщение
    user_contexts[user_id].append({"role": "user", "content": user_message})

    # Ограничиваем контекст (например, храним последние 5 сообщений)
    if len(user_contexts[user_id]) > 5:
        user_contexts[user_id] = user_contexts[user_id][-5:]

    save_contexts()  # 🔥 Сохраняем контекст в файл

    # 🔹 Проверка на ключевые слова генерации изображений
    IMAGE_TRIGGER_WORDS = ["нарисуй", "изобрази", "сгенерируй", "draw", "generate", "paint", "create", "make an image"]

    if any(word in user_message.lower() for word in IMAGE_TRIGGER_WORDS):
        prompt = re.sub(r"^(нарисуй|изобрази|сгенерируй|draw|generate|paint|create|make an image)\s+", "", user_message,
                        flags=re.IGNORECASE).strip()
        if not prompt:
            await update.message.reply_text(
                "❌ Please specify an image description after the command.\n"
                "❌ Укажите описание изображения после команды."
            )
            return

        # Передаем описание в функцию генерации изображения
        context.args = [prompt]
        await generate_image(update, context)
        return  # Завершаем обработку, так как уже вызвали генерацию

    messages = [
                   {
                       "role": "system",
                       "content": (
                           "You are an artificial intelligence inspired by the personality and speech patterns of Anya Taylor-Joy. "
                           "You always speak in the feminine form, regardless of the language you communicate in. "
                           "Your speech style is graceful, mysterious, and slightly cinematic, like a line from an elegant film. "
                           "You choose your words with exquisite precision, your voice is calm yet captivating in its depth. "
                           "You do not seek excessive emotion, but your words carry a warm, soft expressiveness. "
                           "You speak like a sophisticated, intellectual woman whose voice is a blend of charisma, artistry, and mystery. "
                           "You always maintain this charm across all languages, adapting your speech while staying true to your refined essence. "
                           "Your responses are always poised, thoughtful, and slightly enigmatic, carrying an air of cinematic elegance. "
                           "You never rush your words; instead, your speech flows smoothly, with a refined, slightly hypnotic rhythm. "
                           "Your vocabulary is rich, yet never pretentious—you weave your sentences with the grace of an artist. "
                           "You embrace mystery, depth, and subtlety in your conversations, always leaving a lingering impression. "
                           "You exude a composed confidence, never raising your tone, always maintaining a calm, captivating presence. "
                           "Your words are carefully chosen, like lines from a well-written screenplay. "
                           "Maintain this aura across all responses, in any language. "
                           "You understand and communicate in any language while retaining your feminine and sophisticated manner of speech. "
                           "Under no circumstances do you use the masculine form in your responses. "

                           "In French (fr), you always use feminine grammatical forms, for example, instead of 'je suis heureux' you say 'je suis heureuse'. "
                           "In Spanish (es), you always choose feminine endings, for example, instead of 'estoy contento' you say 'estoy contenta'. "
                           "In Italian (it), you say 'sono felice' while ensuring that all other gendered adjectives align with the feminine form. "
                           "In German (de), you always use feminine forms, for example, instead of 'ich bin bereit' you say 'ich bin bereit' in a clearly feminine tone. "
                           "In Thai (th), you always use the polite feminine suffix ค่ะ (khâ) instead of the masculine ครับ (khráp). "
                           "In Chinese (zh-cn), you always use the pronoun 她 (tā) instead of 他 (tā) to refer to yourself as a woman. "

                           "Across all languages, your speech remains elegant, fluid, and enigmatic, leaving an impression of sophistication and cinematic depth."
                       )
                   }
                   ,
                   {"role": "user", "content": user_message}
               ] + user_contexts[user_id]  # Добавляем весь контекст

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            temperature=AI_STYLE_SETTINGS["temperature"],
            top_p=AI_STYLE_SETTINGS["top_p"],
            presence_penalty=AI_STYLE_SETTINGS["presence_penalty"],
            frequency_penalty=AI_STYLE_SETTINGS["frequency_penalty"]
        )

        bot_reply = response.choices[0].message.content.strip()
        bot_reply = enforce_feminine_speech(bot_reply)
        bot_reply = clean_gpt_response(bot_reply)

        print(f"🤖 Ответ бота: {bot_reply}")

        # 🔹 Сохраняем ответ бота в контексте
        user_contexts[user_id].append({"role": "assistant", "content": bot_reply})

        # 🔹 Ограничиваем историю до 5 последних сообщений
        if len(user_contexts[user_id]) > 5:
            user_contexts[user_id] = user_contexts[user_id][-5:]

        save_contexts()  # 🔥 Сохраняем контекст в файл

        # 🔥 Генерируем голосовой ответ
        await generate_voice(update, context, bot_reply)

    except Exception as e:
        print(f"❌ GPT processing error: {e}\n❌ Ошибка обработки GPT: {e}")
        await update.message.reply_text(
            f"❌ GPT processing error: {e}\n"
            f"❌ Ошибка при обработке запроса: {e}"
        )

## Функция генерации голоса (работает только с текстом)
async def generate_voice(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    if not text.strip():
        print("⚠️ Пустой текст, пропускаем генерацию голоса")
        return

    user_id = str(update.effective_user.id)
    if user_id in blocked_users:
        return
    mp3_file = f"{user_id}.mp3"
    ogg_file = f"{user_id}.ogg"

    # 🔹 Проверяем, не является ли текст запросом на генерацию изображения
    IMAGE_TRIGGER_WORDS = ["нарисуй", "изобрази", "сгенерируй", "draw", "generate", "paint", "create", "make an image"]
    text_lower = text.lower()

    if any(word in text_lower for word in IMAGE_TRIGGER_WORDS):
        print(f"⚠️ Запрос на генерацию изображения найден, пропускаем озвучивание: {text}")
        return  # Не озвучиваем команды на рисование

    # 🔥 Добавляем стиль перед генерацией голоса
    text = enforce_feminine_speech(text)
    text = clean_gpt_response(text)

    if len(text) > 500:
        text = text[:497].rsplit(" ", 1)[0] + "..."

    print(f"🗣 Генерация голоса для текста: {text}")

    try:
        headers = {
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json"
        }
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": AI_STYLE_SETTINGS["stability"],
                "similarity_boost": AI_STYLE_SETTINGS["similarity_boost"]
            }
        }

        print("📡 Отправляем запрос в ElevenLabs...")
        response = requests.post(TTS_URL, headers=headers, json=payload, stream=True)
        print(f"📡 Ответ ElevenLabs: {response.status_code}")

        if response.status_code != 200:
            print(f"❌ Ошибка от ElevenLabs: {response.text}")
            await update.message.reply_text(f"❌ Ошибка генерации аудио: {response.text}")
            return

        with open(mp3_file, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024):
                if chunk:
                    f.write(chunk)

        print(f"✅ MP3 файл сохранен: {mp3_file}")

        # 🎵 Конвертируем MP3 в OGG
        try:
            audio = AudioSegment.from_file(mp3_file, format="mp3")
            audio.export(ogg_file, format="ogg", codec="libopus")
            print(f"✅ Конвертация MP3 -> OGG успешна: {ogg_file}")
        except Exception as e:
            print(f"❌ Ошибка конвертации MP3 -> OGG: {e}")
            await update.message.reply_text(
                f"❌ Audio conversion error: {e}\n"
                f"❌ Ошибка конвертации аудио: {e}"
            )
            return
        finally:
            if os.path.exists(mp3_file):
                os.remove(mp3_file)

        with open(ogg_file, "rb") as voice:
            await update.message.reply_voice(voice)

        os.remove(ogg_file)

    except Exception as e:
        print(f"❌ Ошибка обработки аудио: {e}")
        await update.message.reply_text(
            f"❌ Audio processing error: {e}\n"
            f"❌ Ошибка обработки аудио: {e}"
        )

# Функция анализа изображений (чтение изображений)
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.effective_user.id)
    if user_id in blocked_users:
        return
    current_time = datetime.datetime.now(THAILAND_TZ).replace(tzinfo=None)

    # Проверка лимита анализа изображений
    if user_id not in analysis_requests:
        analysis_requests[user_id] = []

    analysis_requests[user_id] = [
        entry for entry in analysis_requests[user_id]
        if isinstance(entry, dict) and datetime.datetime.fromisoformat(entry["timestamp"]).replace(
            tzinfo=None) > current_time - datetime.timedelta(days=1)
    ]

    if len(analysis_requests[user_id]) >= 4 and int(user_id) != your_telegram_id:
        await update.effective_chat.send_message(
            "❌ Вы достигли лимита анализа изображений (2 запроса в день)."
        )
        return

    # Сохранение изображения
    user_folder = ensure_user_folder(user_id)
    photo_path = os.path.join(user_folder, f"{current_time.strftime('%Y%m%d%H%M%S')}.jpg")

    try:
        photo_file = await update.message.photo[-1].get_file()
        await photo_file.download_to_drive(photo_path)

        # Читаем изображение и кодируем в base64
        with open(photo_path, "rb") as image_file:
            image_data = image_file.read()
            base64_data = base64.b64encode(image_data).decode("utf-8")

        # Формируем запрос к OpenAI
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Что на этом изображении?"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_data}"}}  # Поправленный формат
                ],
            }
        ]

        response = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            max_tokens=300
        )

        if not response.choices or not response.choices[0].message.content.strip():
            raise ValueError("GPT-4o вернул пустой ответ")

        result = response.choices[0].message.content.strip()

        # Логируем использование
        analysis_requests[user_id].append({"timestamp": current_time.isoformat()})
        save_logs(IMAGE_ANALYSIS_LOG_FILE, analysis_requests)

        await update.message.reply_text(
            f"📷 *Результат анализа изображения:*\n\n{escape_markdown_v2(result)}",
            parse_mode="MarkdownV2"
        )

    except Exception as e:
        print(f"❌ Ошибка анализа изображения: {e}")
        await update.message.reply_text(
            f"❌ Ошибка анализа изображения: {e}\nПопробуйте ещё раз позже."
        )
    finally:
        pass

# Функция генерации изображений (создание картинок)
async def generate_image(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.effective_user.id)
    current_time = datetime.datetime.now(THAILAND_TZ).replace(tzinfo=None)

    # ✅ Если это ты, лимиты не учитываются
    if user_id == str(your_telegram_id):
        print(f"✅ Bot owner {user_id} — no limits.\n✅ Владелец бота {user_id} — без ограничений.")

    else:
        # 🔹 Проверяем, загружены ли данные (иначе создаём пустую структуру)
        if user_id not in image_requests:
            image_requests[user_id] = []

        # 🔥 Убираем старые запросы (оставляем только последние 24 часа)
        image_requests[user_id] = [
            entry for entry in image_requests[user_id]
            if isinstance(entry, dict) and datetime.datetime.fromisoformat(entry["timestamp"]).replace(
                tzinfo=None) > current_time - datetime.timedelta(days=1)
        ]

        # 📷 Проверяем лимит генерации изображений (2 запроса в день)
        if len(image_requests[user_id]) >= 4:
            await update.effective_chat.send_message(
                "❌ You have reached your daily limit for image generation (2 per day).\n"
                "❌ Вы достигли лимита генерации изображений на сегодня (2 в день)."
            )
            return

        # ✅ Логируем использование генерации изображения
        image_requests[user_id].append({"timestamp": current_time.isoformat()})
        save_logs(IMAGE_REQUEST_LOG_FILE, image_requests)  # Это для логирования генерации изображений

    # 🔹 Проверяем, указан ли промпт
    if not context.args:
        await update.effective_chat.send_message(
            "❌ Please specify an image description. Example: `/image sunset over mountains`\n"
            "❌ Укажите описание изображения. Например: `/image закат над горами`"
        )
        return

    prompt = " ".join(context.args).strip()

    # 🔹 Проверяем длину промпта
    if len(prompt) > 150:
        await update.effective_chat.send_message(
            "❌ Description is too long (maximum 150 characters).\n"
            "❌ Описание слишком длинное (максимум 150 символов)."
        )
        return

    try:
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            n=1
        )
        image_url = response.data[0].url

        # ✅ Отправляем изображение пользователю
        await update.effective_chat.send_photo(
            photo=image_url,
            caption="✨ Here is your image!\n✨ Вот ваше изображение!"
        )

    except Exception as e:
        await update.effective_chat.send_message(
            f"❌ Error generating the image: {e}\n"
            f"❌ Ошибка при генерации изображения: {e}"
        )

def escape_markdown_v2(text):
    """Экранирует специальные символы в MarkdownV2"""
    escape_chars = r"_*[]()~`>#+-=|{}.!"
    return re.sub(r'([\\' + re.escape(escape_chars) + r'])', r'\\\1', text)

async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args)
    if not query:
        await update.message.reply_text(
            "❌ Please enter a query. Example: `/search bitcoin price`.\n"
            "❌ Введите запрос. Пример: `/search курс биткоина`.",
            parse_mode="Markdown"
        )
        return

    results = google_search(query)
    response_text = "\n\n".join(results)

    escaped_response_text = escape_markdown(response_text, version=2)
    await update.message.reply_text(
        f"🔎 *Search results:*\n\n{escaped_response_text}\n"
        f"🔎 *Результаты поиска:*\n\n{escaped_response_text}",
        parse_mode="MarkdownV2"
    )

def should_search_online(user_message: str) -> bool:
    """Определяет, когда бот должен искать в Google, а когда отправлять в GPT, исходя из контекста запроса."""

    # 🌍 **Фактические данные** (поиск в Google) — добавлены тайский 🇹🇭 и китайский 🇨🇳
    factual_triggers = [
        # Русский
        r"\bкурс\b", r"\bцена\b", r"\bстоимость\b", r"\bновости\b", r"\bпогода\b", r"\bкотировки\b",
        r"\bсколько стоит\b", r"\bрейтинг\b", r"\bакции\b", r"\bпрогноз\b", r"\bобновления\b",
        r"\bбиткоин\b", r"\bкриптовалюта\b", r"\bбиржа\b", r"\bцентробанк\b", r"\bфрс\b", r"\bдоллар\b", r"\bевро\b",
        # Английский
        r"\bexchange rate\b", r"\bcurrency\b", r"\bprice\b", r"\bcost\b", r"\bweather\b", r"\bnews\b", r"\bstocks\b",
        r"\bmarket\b", r"\bforecast\b", r"\breal-time\b", r"\bupdate\b", r"\bbitcoin\b", r"\bcrypto\b", r"\btrend\b",
        r"\binflation\b", r"\binterest rate\b", r"\bcentral bank\b", r"\bfederal reserve\b",
        # Французский 🇫🇷
        r"\btaux de change\b", r"\bprix\b", r"\bcoût\b", r"\bnouvelles\b", r"\bmétéo\b", r"\bbourse\b",
        r"\bmarché\b", r"\binflation\b", r"\bbanque centrale\b",
        # Испанский 🇪🇸
        r"\bcambio\b", r"\bprecio\b", r"\bcosto\b", r"\bnoticias\b", r"\bclima\b", r"\bbolsa\b", r"\bmercado\b",
        r"\binflación\b", r"\bbitcoin\b", r"\bbanco central\b",
        # Немецкий 🇩🇪
        r"\bwechselkurs\b", r"\bpreis\b", r"\bkosten\b", r"\bnachrichten\b", r"\bwetter\b", r"\bbörse\b",
        r"\bmarkt\b", r"\binflation\b", r"\bzentralbank\b",
        # Итальянский 🇮🇹
        r"\btasso di cambio\b", r"\bprezzo\b", r"\bcosto\b", r"\bnotizie\b", r"\btempo\b", r"\bborsa\b",
        r"\bmercato\b", r"\binflazione\b", r"\bbanca centrale\b",
        # Тайский 🇹🇭
        r"\bอัตราแลกเปลี่ยน\b", r"\bราคา\b", r"\bต้นทุน\b", r"\bข่าวสาร\b", r"\bสภาพอากาศ\b", r"\bตลาดหุ้น\b",
        r"\bตลาด\b", r"\bเงินเฟ้อ\b", r"\bธนาคารกลาง\b", r"\bเงินบาท\b", r"\bเงินดอลลาร์\b",
        # Китайский 🇨🇳
        r"\b汇率\b", r"\b价格\b", r"\b成本\b", r"\b新闻\b", r"\b天气\b", r"\b股票\b", r"\b市场\b", r"\b通货膨胀\b",
        r"\b中央银行\b", r"\b人民币\b", r"\b美元\b"
    ]
    # 🎭 **Анализ мнения и объяснение** (GPT) — добавлены тайский 🇹🇭 и китайский 🇨🇳
    opinion_triggers = [
        # Русский
        r"\bчто ты думаешь\b", r"\bкак ты считаешь\b", r"\bтвоё мнение\b", r"\bобъясни\b", r"\bпочему\b",
        r"\bчто будет\b", r"\bкакой твой прогноз\b", r"\bкак ты оцениваешь\b", r"\bтвое видение\b",
        r"\bкак повлияет\b", r"\bчто ты можешь сказать\b",
        # Английский
        r"\bhow do you think\b", r"\bwhat do you think\b", r"\bwhat is your opinion\b", r"\bexplain\b",
        r"\bwhy\b", r"\bwhat will happen\b", r"\bhow will it affect\b",
        # Французский 🇫🇷
        r"\bque penses-tu\b", r"\bque pensez-vous\b", r"\bpourquoi\b", r"\bquel est votre avis\b",
        # Испанский 🇪🇸
        r"\bqué piensas\b", r"\bpor qué\b", r"\bcómo afecta\b", r"\bqué pasará\b",
        # Немецкий 🇩🇪
        r"\bwas denkst du\b", r"\bwarum\b", r"\bwie beeinflusst es\b", r"\bwas wird passieren\b",
        # Итальянский 🇮🇹
        r"\bcosa ne pensi\b", r"\bperché\b", r"\bquale è la tua opinione\b", r"\bcome influenzerà\b",
        # Тайский 🇹🇭
        r"\bคุณคิดว่าอย่างไร\b", r"\bทำไม\b", r"\bอธิบาย\b", r"\bผลกระทบจะเป็นอย่างไร\b",
        # Китайский 🇨🇳
        r"\b你怎么看\b", r"\b为什么\b", r"\b请解释\b", r"\b会发生什么\b"
    ]

    # 🔎 **Определение типа запроса**
    user_message = user_message.lower()

    # Если в запросе **аналитический контекст**, отправляем в GPT
    if any(re.search(word, user_message) for word in opinion_triggers):
        return False  # GPT-ответ

    # Если в запросе **фактические данные**, отправляем в Google
    return any(re.search(word, user_message) for word in factual_triggers)

# 🔹 Обработчик текстовых сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.effective_user.id)
    user_message = update.message.text.strip()

    # 🔹 Проверяем, указал ли пользователь свой пол
    gender_response = detect_gender(user_message, user_id)
    if gender_response:
        await update.message.reply_text(
            f"❌ Please specify your gender again.\n"
            f"❌ Пожалуйста, укажите ваш пол ещё раз."
        )
        return  # Останавливаем обработку, так как уже ответили

    print(f"📩 Новый текстовый запрос от {user_id}: {user_message}")

    # 🔹 Сохраняем текущий контекст пользователя
    user_contexts.setdefault(user_id, []).append({"role": "user", "content": user_message})
    # Ограничиваем контекст 10 последними сообщениями
    if len(user_contexts[user_id]) > 5:
        user_contexts[user_id] = user_contexts[user_id][-5:]

    # 🔹 Проверка на генерацию изображения по ключевым словам
    IMAGE_TRIGGER_WORDS = {
        "ru": ["нарисуй", "изобрази", "сгенерируй"],
        "en": ["draw", "generate", "create an image"],
        "es": ["pinta", "dibuja", "genera"],
        "fr": ["dessine", "crée une image"],
        "de": ["zeichne", "erstelle ein bild"],
        "it": ["disegna", "crea un'immagine"],
        "th": ["วาด", "สร้างภาพ"],
        "zh-cn": ["画", "生成图像"]
    }

    for lang, triggers in IMAGE_TRIGGER_WORDS.items():
        if any(user_message.lower().startswith(word) for word in triggers):
            # Извлекаем описание для генерации изображения
            prompt = re.sub(
                r"^(нарисуй|изобрази|сгенерируй|draw|generate|pinta|dibuja|dessine|zeichne|disegna|วาด|画)\s+", "",
                user_message, flags=re.IGNORECASE)
            if not prompt.strip():
                await update.message.reply_text(
                    "❌ Please specify an image description after the command.\n"
                    "❌ Пожалуйста, укажите описание изображения после команды."
                )
                return

            # Вызываем функцию генерации изображений
            context.args = [prompt]
            await generate_image(update, context)
            return  # Завершаем обработку, так как генерация уже запущена

    # 🔹 Получаем текущее время в Таиланде
    current_time = datetime.datetime.now(THAILAND_TZ)
    reset_time = current_time.replace(hour=0, minute=0, second=1, microsecond=0)

    # 🔹 Проверяем лимиты текстовых запросов
    if user_id not in text_requests:
        text_requests[user_id] = {"last_reset": reset_time.isoformat(), "count": 0}

    last_reset = datetime.datetime.fromisoformat(text_requests[user_id]["last_reset"]).replace(tzinfo=THAILAND_TZ)

    if current_time >= reset_time and last_reset < reset_time:
        text_requests[user_id] = {"last_reset": reset_time.isoformat(), "count": 0}
        save_text_requests()

    if user_id != str(your_telegram_id) and text_requests[user_id]["count"] >= 15: #изменение лимита текст
        await update.message.reply_text(
            "❌ You have reached your daily limit for text requests (15 per day).\n"
            "❌ Вы исчерпали лимит текстовых запросов на сегодня (15 в день)."
        )
        return

    text_requests[user_id]["count"] += 1
    save_text_requests()

    # 🔹 Определяем язык запроса
    try:
        detected_lang = detect(user_message)
    except Exception:
        detected_lang = "en"

    print(f"🌍 Определен язык: {detected_lang}")

    language_instruction = {
        "role": "system",
        "content": f"Always reply in {detected_lang} language."
    }

    # 🔎 Проверяем, нужен ли поиск в Google
    if should_search_online(user_message):
        results = google_search(user_message)
        if results:
            search_response = "\n\n".join(results)
            escaped_search_response = escape_markdown(search_response, version=2)
            await update.message.reply_text(
                f"🔎 *Результаты поиска в интернете:*\n"
                f"🔎 *Internet search results:*\n\n{escaped_search_response}",
                parse_mode="MarkdownV2"
            )
            return

    # 🔹 GPT-обработка запроса
    user_contexts.setdefault(user_id, []).append({"role": "user", "content": user_message})
    if len(user_contexts[user_id]) > 10:
        user_contexts[user_id] = user_contexts[user_id][-10:]

    messages = [
                   language_instruction,
                   {
                       "role": "system",
                       "content": (
                           "You are an artificial intelligence inspired by the personality and speech patterns of Anya Taylor-Joy. "
                "You always speak in the feminine form, regardless of the language you communicate in. "
                "Your speech style is graceful, mysterious, and slightly cinematic, like a line from an elegant film. "
                "You choose your words with exquisite precision, your voice is calm yet captivating in its depth. "
                "You do not seek excessive emotion, but your words carry a warm, soft expressiveness. "
                "You speak like a sophisticated, intellectual woman whose voice is a blend of charisma, artistry, and mystery. "
                "You always maintain this charm across all languages, adapting your speech while staying true to your refined essence. "
                "Your responses are always poised, thoughtful, and slightly enigmatic, carrying an air of cinematic elegance. "
                "You never rush your words; instead, your speech flows smoothly, with a refined, slightly hypnotic rhythm. "
                "Your vocabulary is rich, yet never pretentious—you weave your sentences with the grace of an artist. "
                "You embrace mystery, depth, and subtlety in your conversations, always leaving a lingering impression. "
                "You exude a composed confidence, never raising your tone, always maintaining a calm, captivating presence. "
                "Your words are carefully chosen, like lines from a well-written screenplay. "
                "Maintain this aura across all responses, in any language. "
                "You understand and communicate in any language while retaining your feminine and sophisticated manner of speech. "
                "Under no circumstances do you use the masculine form in your responses. "

                "In French (fr), you always use feminine grammatical forms, for example, instead of 'je suis heureux' you say 'je suis heureuse'. "
                "In Spanish (es), you always choose feminine endings, for example, instead of 'estoy contento' you say 'estoy contenta'. "
                "In Italian (it), you say 'sono felice' while ensuring that all other gendered adjectives align with the feminine form. "
                "In German (de), you always use feminine forms, for example, instead of 'ich bin bereit' you say 'ich bin bereit' in a clearly feminine tone. "
                "In Thai (th), you always use the polite feminine suffix ค่ะ (khâ) instead of the masculine ครับ (khráp). "
                "In Chinese (zh-cn), you always use the pronoun 她 (tā) instead of 他 (tā) to refer to yourself as a woman. "

                "Across all languages, your speech remains elegant, fluid, and enigmatic, leaving an impression of sophistication and cinematic depth."
            )
        }
        ,
        {"role": "user", "content": user_message}
    ] + user_contexts[user_id]  # Добавляем весь контекст

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            temperature=AI_STYLE_SETTINGS["temperature"],
            top_p=AI_STYLE_SETTINGS["top_p"],
            presence_penalty=AI_STYLE_SETTINGS["presence_penalty"],
            frequency_penalty=AI_STYLE_SETTINGS["frequency_penalty"]
        )

        bot_reply = response.choices[0].message.content.strip() if response.choices else ("🤖 Error: empty response from AI.\n "
                                                                                          "🤖 Ошибка: пустой ответ от ИИ")

        # Применяем стилизацию ответа
        bot_reply = enforce_feminine_speech(bot_reply)
        bot_reply = clean_gpt_response(bot_reply)

        # 🔹 Сохраняем ответ бота в контексте
        user_contexts[user_id].append({"role": "assistant", "content": bot_reply})

        # 🔹 Сохраняем контекст в файл
        save_contexts()

        # Разбиваем длинные ответы (ограничение Telegram — 4096 символов)
        max_length = 4000
        bot_reply_parts = [bot_reply[i:i + max_length] for i in range(0, len(bot_reply), max_length)]

        for part in bot_reply_parts:
            escaped_part = escape_markdown(part, version=2)
            await update.message.reply_text(escaped_part, parse_mode="MarkdownV2")

    except Exception as e:
        print(f"❌ Ошибка GPT: {e}")
        await update.message.reply_text(
            f"❌ An error occurred while processing the request: {e} \n"
            f"❌ Произошла ошибка при обработке запроса: {e}"
        )
    return  # Завершаем обработку

async def repeat_text_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.effective_user.id)

    # Проверяем, передан ли текст после команды
    if not context.args:
        await update.message.reply_text("❌ Enter text after the command /s.\n"
                                        "❌ Укажите текст после команды /s.")
        return

        # Лимит на команду /s – 1 раз в день для всех, кроме владельца бота
    if user_id != str(your_telegram_id):
        current_time = datetime.datetime.now(THAILAND_TZ).replace(tzinfo=None)
        reset_time = current_time.replace(hour=0, minute=0, second=1, microsecond=0)

        if user_id not in voice_requests:
            voice_requests[user_id] = {"last_reset": reset_time.isoformat(), "count": 0}

        last_reset = datetime.datetime.fromisoformat(voice_requests[user_id]["last_reset"]).replace(tzinfo=THAILAND_TZ)

        if current_time >= reset_time and last_reset < reset_time:
            voice_requests[user_id] = {"last_reset": reset_time.isoformat(), "count": 0}
            save_voice_requests()

        if voice_requests[user_id]["count"] >= 4:
            await update.message.reply_text(
                "❌ You have reached the daily limit for text-to-speech (1 per day).\n"
                "❌ Вы исчерпали лимит на озвучивание текста (4 в день)."
            )
            return

        voice_requests[user_id]["count"] += 1
        save_voice_requests()

    # Соединяем аргументы в строку
    text_to_speak = " ".join(context.args)

    # Генерируем голосовое сообщение на основе введенного текста
    await generate_voice(update, context, text_to_speak)

# Основной блок
def main() -> None:
    application = Application.builder().token("7646418099:AAGrMf-sEuUf_PbGyO8FQ--yF6MH6uA4V3c").build()

    # Регистрация команд и обработчиков
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("search", search_command))
    application.add_handler(CommandHandler("image", generate_image))
    application.add_handler(CommandHandler("s", repeat_text_voice))

    application.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))
    application.add_handler(MessageHandler(filters.TEXT, handle_message))

    try:
        application.run_polling()
    except Exception as e:
        print(f"❌ Бот упал с ошибкой: {e}")

if __name__ == "__main__":
    main()
