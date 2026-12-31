"""What the WhatsApp menu says, per language (ADR-088).

Adding a language is one entry in `LANGUAGES` and one column of `_TEXTS`;
adding a sentence is one row. `tests/unit/test_whatsapp_menu.py` checks that
every row has every language and fits WhatsApp's label limits.
"""

from __future__ import annotations

#: Code -> the language's own name, as shown on its button.
LANGUAGES: dict[str, str] = {"en": "English", "hi": "हिन्दी", "mr": "मराठी"}
DEFAULT_LANGUAGE = "en"

#: Shown before a language is known, so it speaks all of them. It carries the
#: gas leak number: nothing else is answered until a language is picked.
CHOOSE_LANGUAGE = (
    "Please choose your language.\n"
    "कृपया अपनी भाषा चुनें।\n"
    "कृपया तुमची भाषा निवडा.\n\n"
    "Gas leak / गैस लीक / गॅस गळती: 1906"
)

_TEXTS: dict[str, tuple[str, str, str]] = {
    # key: (English, Hindi, Marathi)
    "greeting": (
        "Hello {name} 👋 How can we help?",
        "नमस्ते {name} 👋 हम आपकी क्या मदद करें?",
        "नमस्कार {name} 👋 आम्ही तुमची काय मदत करू?",
    ),
    "choose": ("Choose an option", "विकल्प चुनें", "पर्याय निवडा"),
    "menu": ("Main menu", "मुख्य मेनू", "मुख्य मेनू"),
    "book": ("Book a refill", "सिलेंडर बुक करें", "सिलिंडर बुक करा"),
    "track": ("Track my order", "ऑर्डर ट्रैक करें", "ऑर्डर ट्रॅक करा"),
    "cancel_order": ("Cancel an order", "ऑर्डर रद्द करें", "ऑर्डर रद्द करा"),
    "pay": ("Pay online", "ऑनलाइन भुगतान", "ऑनलाइन पेमेंट"),
    "complaint": ("Raise a complaint", "शिकायत दर्ज करें", "तक्रार नोंदवा"),
    "leak": ("Gas leak", "गैस लीक", "गॅस गळती"),
    "staff": ("Talk to staff", "स्टाफ से बात करें", "स्टाफशी बोला"),
    "language": ("Change language", "भाषा बदलें", "भाषा बदला"),
    "which_cylinder": (
        "Which cylinder would you like?",
        "आपको कौन सा सिलेंडर चाहिए?",
        "तुम्हाला कोणता सिलिंडर हवा आहे?",
    ),
    "how_many": ("How many cylinders?", "कितने सिलेंडर?", "किती सिलिंडर?"),
    "which_day": ("When should we deliver?", "डिलीवरी कब चाहिए?", "डिलिव्हरी कधी हवी?"),
    "today": ("Today", "आज", "आज"),
    "tomorrow": ("Tomorrow", "कल", "उद्या"),
    "day_after": ("Day after tomorrow", "परसों", "परवा"),
    "which_address": (
        "Where should we deliver?",
        "डिलीवरी कहाँ करें?",
        "डिलिव्हरी कुठे करायची?",
    ),
    "summary": (
        "*Please check your order*\n{quantity} x {cylinder}\nPrice: ₹{total}\n"
        "Address: {address}\nDelivery: {date}\nPayment: cash on delivery",
        "*अपना ऑर्डर जाँच लें*\n{quantity} x {cylinder}\nकीमत: ₹{total}\n"
        "पता: {address}\nडिलीवरी: {date}\nभुगतान: डिलीवरी पर नकद",
        "*तुमची ऑर्डर तपासा*\n{quantity} x {cylinder}\nकिंमत: ₹{total}\n"
        "पत्ता: {address}\nडिलिव्हरी: {date}\nपेमेंट: डिलिव्हरीवेळी रोख",
    ),
    "confirm": ("Confirm", "पक्का करें", "पक्की करा"),
    "change": ("Change", "बदलें", "बदला"),
    "cancel": ("Cancel", "रद्द करें", "रद्द करा"),
    "not_booked": (
        "Okay, nothing was booked.",
        "ठीक है, कुछ बुक नहीं हुआ।",
        "ठीक आहे, काहीही बुक झाले नाही.",
    ),
    "stale_summary": (
        "That order summary is out of date. Please book again.",
        "वह ऑर्डर विवरण पुराना हो गया है। कृपया दोबारा बुक करें।",
        "तो ऑर्डर तपशील जुना झाला आहे. कृपया पुन्हा बुक करा.",
    ),
    "booked": (
        "✅ Order *{number}* is booked. The agency will confirm the final price.",
        "✅ ऑर्डर *{number}* बुक हो गया है। एजेंसी अंतिम कीमत की पुष्टि करेगी।",
        "✅ ऑर्डर *{number}* बुक झाली आहे. एजन्सी अंतिम किंमत कळवेल.",
    ),
    "inactive": (
        "Your account is not active yet, so you cannot book here. Please contact the agency.",
        "आपका खाता अभी सक्रिय नहीं है, इसलिए यहाँ बुकिंग नहीं हो सकती। कृपया एजेंसी से संपर्क करें।",
        "तुमचे खाते अजून सक्रिय नाही, त्यामुळे इथे बुकिंग होणार नाही. कृपया एजन्सीशी संपर्क साधा.",
    ),
    "no_address": (
        "We have no delivery address for you. Please contact the agency.",
        "आपका कोई डिलीवरी पता दर्ज नहीं है। कृपया एजेंसी से संपर्क करें।",
        "तुमचा डिलिव्हरी पत्ता नोंदलेला नाही. कृपया एजन्सीशी संपर्क साधा.",
    ),
    "no_cylinders": (
        "No cylinder is available to book right now. Please contact the agency.",
        "अभी बुकिंग के लिए कोई सिलेंडर उपलब्ध नहीं है। कृपया एजेंसी से संपर्क करें।",
        "सध्या बुकिंगसाठी सिलिंडर उपलब्ध नाही. कृपया एजन्सीशी संपर्क साधा.",
    ),
    "which_order": ("Which order?", "कौन सा ऑर्डर?", "कोणती ऑर्डर?"),
    "no_orders": (
        "You have no orders yet.",
        "आपका अभी कोई ऑर्डर नहीं है।",
        "तुमची अजून एकही ऑर्डर नाही.",
    ),
    "no_open_orders": (
        "You have no open orders.",
        "आपका कोई चालू ऑर्डर नहीं है।",
        "तुमची कोणतीही चालू ऑर्डर नाही.",
    ),
    "order_status": (
        "Order *{number}*\nStatus: {status}\nDelivery: {date}",
        "ऑर्डर *{number}*\nस्थिति: {status}\nडिलीवरी: {date}",
        "ऑर्डर *{number}*\nस्थिती: {status}\nडिलिव्हरी: {date}",
    ),
    "driver": ("Driver: {driver}", "ड्राइवर: {driver}", "ड्रायव्हर: {driver}"),
    "confirm_cancel": (
        "Cancel order *{number}*?",
        "ऑर्डर *{number}* रद्द करें?",
        "ऑर्डर *{number}* रद्द करायची?",
    ),
    "yes_cancel": ("Yes, cancel it", "हाँ, रद्द करें", "होय, रद्द करा"),
    "cancelled": (
        "Order *{number}* is cancelled.",
        "ऑर्डर *{number}* रद्द कर दिया गया है।",
        "ऑर्डर *{number}* रद्द केली आहे.",
    ),
    "cancel_pending": (
        "Your order is on its way, so the agency has to approve the cancellation.",
        "आपका ऑर्डर रास्ते में है, इसलिए रद्द करने के लिए एजेंसी की मंज़ूरी चाहिए।",
        "तुमची ऑर्डर वाटेत आहे, त्यामुळे रद्द करण्यासाठी एजन्सीची मंजुरी लागेल.",
    ),
    "pay_link": (
        "Pay ₹{amount} for order *{number}* here:\n{url}",
        "ऑर्डर *{number}* के लिए ₹{amount} यहाँ भरें:\n{url}",
        "ऑर्डर *{number}* साठी ₹{amount} इथे भरा:\n{url}",
    ),
    "pay_unavailable": (
        "Online payment is not available for this order. Please pay on delivery.",
        "इस ऑर्डर के लिए ऑनलाइन भुगतान उपलब्ध नहीं है। कृपया डिलीवरी पर भुगतान करें।",
        "या ऑर्डरसाठी ऑनलाइन पेमेंट उपलब्ध नाही. कृपया डिलिव्हरीवेळी पैसे द्या.",
    ),
    "which_problem": ("What is the problem?", "क्या समस्या है?", "काय समस्या आहे?"),
    "late": ("Late delivery", "देर से डिलीवरी", "उशिरा डिलिव्हरी"),
    "damaged": ("Damaged cylinder", "खराब सिलेंडर", "खराब सिलिंडर"),
    "short": ("Less gas / weight", "गैस / वज़न कम", "गॅस / वजन कमी"),
    "billing": ("Billing problem", "बिल की समस्या", "बिलाची समस्या"),
    "driver_conduct": ("Driver behaviour", "ड्राइवर का व्यवहार", "ड्रायव्हरची वागणूक"),
    "other": ("Something else", "कुछ और", "इतर काही"),
    "describe": (
        "Please type a few words about the problem.",
        "कृपया समस्या के बारे में कुछ शब्द लिखें।",
        "कृपया समस्येबद्दल थोडक्यात लिहा.",
    ),
    "complaint_raised": (
        "Your complaint is registered. The agency will look into it.",
        "आपकी शिकायत दर्ज हो गई है। एजेंसी इसे देखेगी।",
        "तुमची तक्रार नोंदवली आहे. एजन्सी ती पाहील.",
    ),
    "leak_advice": (
        "⚠️ *Gas leak*\n1. Turn off the regulator.\n2. Open doors and windows.\n"
        "3. Do not use switches or flames.\n4. Call *1906* now.\n\n"
        "We have also alerted the agency.",
        "⚠️ *गैस लीक*\n1. रेगुलेटर बंद करें।\n2. दरवाज़े-खिड़कियाँ खोलें।\n"
        "3. बिजली के स्विच या आग का इस्तेमाल न करें।\n4. तुरंत *1906* पर फ़ोन करें।\n\n"
        "हमने एजेंसी को भी सूचित कर दिया है।",
        "⚠️ *गॅस गळती*\n1. रेग्युलेटर बंद करा.\n2. दारे-खिडक्या उघडा.\n"
        "3. विजेची बटणे किंवा आग वापरू नका.\n4. लगेच *1906* वर फोन करा.\n\n"
        "आम्ही एजन्सीलाही कळवले आहे.",
    ),
    "leak_advice_only": (
        "⚠️ *Gas leak*: turn off the regulator, open doors and windows, avoid switches "
        "and flames, and call *1906* now.",
        "⚠️ *गैस लीक*: रेगुलेटर बंद करें, दरवाज़े-खिड़कियाँ खोलें, स्विच और आग से बचें, और तुरंत *1906* पर फ़ोन करें।",
        "⚠️ *गॅस गळती*: रेग्युलेटर बंद करा, दारे-खिडक्या उघडा, बटणे आणि आग टाळा, आणि लगेच *1906* वर फोन करा.",
    ),
    "staff_coming": (
        "A member of our team will reply here.",
        "हमारी टीम का कोई सदस्य यहाँ जवाब देगा।",
        "आमच्या टीममधील कोणीतरी इथे उत्तर देईल.",
    ),
    "failed": (
        "Sorry, that could not be done.",
        "क्षमा करें, यह नहीं हो सका।",
        "क्षमस्व, हे होऊ शकले नाही.",
    ),
    "status_booked": ("Booked", "बुक हो गया", "बुक झाली"),
    "status_confirmed": ("Confirmed", "पक्का हो गया", "निश्चित झाली"),
    "status_assigned": ("Assigned to a driver", "ड्राइवर को दिया गया", "ड्रायव्हरकडे दिली"),
    "status_ready_for_dispatch": ("Ready to send", "भेजने के लिए तैयार", "पाठवण्यास तयार"),
    "status_out_for_delivery": ("Out for delivery", "रास्ते में है", "वाटेत आहे"),
    "status_delivered": ("Delivered", "डिलीवर हो गया", "पोहोचवली"),
    "status_cancelled": ("Cancelled", "रद्द", "रद्द"),
}

_COLUMN = {code: index for index, code in enumerate(LANGUAGES)}


def text(key: str, language: str | None, **values: object) -> str:
    row = _TEXTS[key]
    template = row[_COLUMN.get(language or DEFAULT_LANGUAGE, 0)]
    return template.format(**values) if values else template


def status_text(status: str, language: str | None) -> str:
    key = f"status_{status}"
    return text(key, language) if key in _TEXTS else status.replace("_", " ").capitalize()
