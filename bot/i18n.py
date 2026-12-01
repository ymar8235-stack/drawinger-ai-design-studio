"""Drawinger — AI DESIGN STUDIO bot: Arabic (RTL) + English strings.

Bot display name: Drawinger. Product line: AI DESIGN STUDIO.
Free for everyone: no login, no paywall, no trial codes.
"""
from __future__ import annotations

STRINGS = {
    "en": {
        "welcome": (
            "Welcome to *Drawinger — AI DESIGN STUDIO*.\n"
            "Your professional AI-powered design workspace. "
            "Choose a category:"),
        "cat1": "BRANDING & VECTOR",
        "cat2": "PHOTOSHOP & AI IMAGING",
        "back": "« Back",
        "home": "⌂ Home",
        "choose_tool": "Choose a tool:",
        "send_file_image": "Send your image now (PNG, JPG, JPEG, WebP — as a photo or a file).",
        "send_file_svg": "Send your file now (SVG, or a PNG/JPG/WebP image).",
        "send_brief": "Send the brief as one message. Format:\n{brief_format}",
        "file_received": "File received. {detail}",
        "bad_file": "That file will not work: {reason}\nTry another file.",
        "processing": "Working on it…",
        "done": "Done. Your files:",
        "failed": "Sorry, this job failed: {reason}. You can try again.",
        "warnings_note": "Honest quality notes:\n{warnings}",
        "another": "↻ Process another",
        "main_menu": "⌂ Main menu",
        "rate_limited": "Easy — you hit the rate limit ({limit} jobs per {window} min). Try again in a moment.",
        "queue_full": "The studio is busy right now. Your job is queued; I will message you when it starts.",
        "job_started": "Your job started…",
        "cancel": "Cancel",
        "help": "Drawinger — AI DESIGN STUDIO. Free design tools by Ahmed Ammar. Pick a category, pick a tool, send your file, get pro results.",
        "lang_name": "English",
        "switch_lang": "العربية",
        "no_tools_yet": "This category opens soon — its tools are being finished one by one.",
    },
    "ar": {
        "welcome": (
            "أهلاً بك في *Drawinger — AI DESIGN STUDIO*.\n"
            "مساحة التصميم الاحترافية المدعومة بالذكاء الاصطناعي. "
            "اختار القسم:"),
        "cat1": "البراندنج والفيكتور",
        "cat2": "الفوتوشوب وصور الذكاء الاصطناعي",
        "back": "« رجوع",
        "home": "⌂ الرئيسية",
        "choose_tool": "اختار الأداة:",
        "send_file_image": "ابعت الصورة دلوقتي (PNG أو JPG أو WebP — كصورة أو كملف).",
        "send_file_svg": "ابعت الملف دلوقتي (SVG أو صورة PNG/JPG/WebP).",
        "send_brief": "ابعت البريف في رسالة واحدة بالشكل ده:\n{brief_format}",
        "file_received": "الملف وصل. {detail}",
        "bad_file": "الملف ده مش هينفع: {reason}\nجرب ملف تاني.",
        "processing": "شغال عليها…",
        "done": "خلصت. ملفاتك:",
        "failed": "للأسف العملية فشلت: {reason}. ممكن تجرب تاني.",
        "warnings_note": "ملاحظات جودة بصراحة:\n{warnings}",
        "another": "↻ عالج ملف تاني",
        "main_menu": "⌂ القائمة الرئيسية",
        "rate_limited": "مهلاً — وصلت للحد الأقصى ({limit} عمليات كل {window} دقيقة). جرب بعد شوية.",
        "queue_full": "الاستوديو مشغول دلوقتي. طلبك في الانتظار وهقولك أول ما يبدأ.",
        "job_started": "طلبك بدأ…",
        "cancel": "إلغاء",
        "help": "Drawinger — AI DESIGN STUDIO. أدوات تصميم مجانية من أحمد عمار. اختار القسم، اختار الأداة، ابعت الملف، واستلم نتيجة احترافية.",
        "lang_name": "العربية",
        "switch_lang": "English",
        "no_tools_yet": "القسم ده هيفتح قريب — أدواته بتتخلص واحدة واحدة.",
    },
}


def t(lang: str, key: str, **kw) -> str:
    table = STRINGS.get(lang, STRINGS["en"])
    s = table.get(key, STRINGS["en"].get(key, key))
    return s.format(**kw) if kw else s
