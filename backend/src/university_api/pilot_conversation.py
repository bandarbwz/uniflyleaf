"""Small local conversation responses. No conversation history leaves the app."""

import re

from university_api.pilot_intent import normalize, social_turn


_TEXT = {
    "check_in": ("I’m doing well, thanks for asking! How can I help today?",
                 "بخير، تسلم! كيف أقدر أساعدك اليوم؟",
                 "Khabar baik, terima kasih! Apa yang boleh saya bantu hari ini?",
                 "我很好，谢谢关心！今天有什么可以帮你？"),
    "greeting": ("Hi! What can I help you with today?",
                 "هلا! كيف أقدر أساعدك اليوم؟",
                 "Hai! Apa yang boleh saya bantu hari ini?",
                 "你好！今天有什么可以帮你？"),
    "thanks": ("You’re welcome! Let me know if you need anything else.",
               "العفو! إذا عندك سؤال ثاني أنا معك.",
               "Sama-sama! Beritahu saya jika ada soalan lain.",
               "不客气！如果还有问题，随时问我。"),
}
_LANGUAGES = ("en", "ar", "ms", "zh")


def social_reply(question, language):
    kind = social_turn(question)
    return _TEXT[kind][_LANGUAGES.index(language if language in _LANGUAGES else "en")] if kind else None


def strip_social_opening(question):
    """Search a substantive clause after a clearly delimited greeting."""
    head, delimiter, rest = re.match(r"^(.*?)([,،.!?؟。！？]|$)(.*)$", question, re.S).groups()
    if delimiter and rest.strip() and social_turn(head) in {"greeting", "check_in"}:
        return rest.strip()
    return question


_GUIDANCE = (
    (re.compile(r"\b(?:exams?|examinations?|invigilators?)\b|الاختبار|الامتحان"),
     ("If you need the current date, venue, or an exception, check the published exam timetable or ask the Examination Unit.",
      "إذا سؤالك عن الموعد الحالي أو القاعة أو استثناء، راجع جدول الاختبارات المنشور أو اسأل وحدة الاختبارات.",
      "Untuk tarikh, tempat atau pengecualian semasa, semak jadual peperiksaan atau tanya Unit Peperiksaan.",
      "如果需要确认当前日期、地点或例外，请查看已发布的考试时间表或联系考试部门。")),
    (re.compile(r"\b(?:fees?|tuition|refunds?|instal+l?ments?)\b|الرسوم|رسوم|التقسيط"),
     ("If this is about your own fees, ask the university’s finance office to confirm which rule applies before making a payment.",
      "إذا السؤال عن رسومك، اسأل القسم المالي في الجامعة عن السياسة اللي تنطبق عليك قبل الدفع.",
      "Jika ini tentang yuran anda, sahkan peraturan yang terpakai dengan pejabat kewangan universiti sebelum membayar.",
      "如果这涉及你的费用，请在付款前向学校财务部门确认适用规定。")),
    (re.compile(r"\b(?:add or drop|registrar|registrations?|enrol+l?ment|credits?)\b|التسجيل|الساعات المعتمده"),
     ("Check the current registration notice or ask the Registrar which instructions apply to your term and programme.",
      "راجع إعلان التسجيل الحالي أو اسأل مكتب التسجيل عن التعليمات اللي تنطبق على فصلك وبرنامجك.",
      "Semak notis pendaftaran semasa atau tanya Pejabat Pendaftar tentang arahan untuk penggal dan program anda.",
      "请查看当前的注册通知，或向注册部门确认适用于你学期和专业的规定。")),
)
_UNCONFIRMED = ("I couldn’t confirm that from the university sources I can use.",
                "ما قدرت أؤكد المعلومة من مصادر الجامعة المتاحة.",
                "Saya tidak dapat mengesahkannya daripada sumber universiti yang tersedia.",
                "我无法从现有的学校资料中确认这点。")


def guidance_reply(question, language):
    """Suggest where to check first without asserting an unverified rule."""
    value = normalize(question)
    matches = [guidance for pattern, guidance in _GUIDANCE if pattern.search(value)]
    if len(matches) != 1:
        return None
    index = _LANGUAGES.index(language if language in _LANGUAGES else "en")
    return f"{_UNCONFIRMED[index]} {matches[0][index]}"
