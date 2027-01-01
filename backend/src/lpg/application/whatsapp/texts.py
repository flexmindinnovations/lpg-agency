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
        (
            "Hello {name} 👋 Thank you for contacting us. How may we help you today?\n"
            "Gas leak? Call 1906."
        ),
        (
            "नमस्ते {name} जी 👋 संपर्क करने के लिए धन्यवाद। आज हम आपकी क्या सेवा कर सकते हैं?\n"
            "गैस लीक? 1906 पर फ़ोन करें।"
        ),
        (
            "नमस्कार {name} जी 👋 संपर्क केल्याबद्दल धन्यवाद. आज आम्ही आपली कशी मदत करू शकतो?\n"
            "गॅस गळती? 1906 वर फोन करा."
        ),
    ),
    "more": ("More options", "और विकल्प", "आणखी पर्याय"),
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
        "Sure. Which cylinder would you like?",
        "ज़रूर। आपको कौन सा सिलेंडर चाहिए?",
        "नक्कीच. आपल्याला कोणता सिलिंडर हवा आहे?",
    ),
    "how_many": (
        "How many cylinders would you like?",
        "आपको कितने सिलेंडर चाहिए?",
        "आपल्याला किती सिलिंडर हवेत?",
    ),
    "which_day": (
        "When would you like it delivered?",
        "आप डिलीवरी कब चाहेंगे?",
        "आपल्याला डिलिव्हरी कधी हवी आहे?",
    ),
    "today": ("Today", "आज", "आज"),
    "tomorrow": ("Tomorrow", "कल", "उद्या"),
    "day_after": ("Day after tomorrow", "परसों", "परवा"),
    "which_address": (
        "Where should we deliver it, please?",
        "कृपया बताएँ, डिलीवरी कहाँ करें?",
        "कृपया सांगा, डिलिव्हरी कुठे करायची?",
    ),
    "summary": (
        (
            "*Please check your order*\n{quantity} x {cylinder}\nPrice: ₹{total}\nAddress: "
            "{address}\nDelivery: {date}\nPayment: cash on delivery\n\nShall we book it?"
        ),
        (
            "*कृपया अपना ऑर्डर जाँच लें*\n{quantity} x {cylinder}\nकीमत: ₹{total}\nपता: "
            "{address}\nडिलीवरी: {date}\nभुगतान: डिलीवरी पर नकद\n\nक्या हम इसे बुक कर दें?"
        ),
        (
            "*कृपया आपली ऑर्डर तपासा*\n{quantity} x {cylinder}\nकिंमत: ₹{total}\nपत्ता: "
            "{address}\nडिलिव्हरी: {date}\nपेमेंट: डिलिव्हरीवेळी रोख\n\nआम्ही ती बुक करू का?"
        ),
    ),
    "confirm": ("Confirm", "पक्का करें", "पक्की करा"),
    "change": ("Change", "बदलें", "बदला"),
    "cancel": ("Cancel", "रद्द करें", "रद्द करा"),
    "not_booked": (
        "No problem, nothing was booked. We are here whenever you need us.",
        "कोई बात नहीं, कुछ बुक नहीं हुआ। जब भी ज़रूरत हो, हम यहाँ हैं।",
        "काही हरकत नाही, काहीही बुक झाले नाही. गरज असेल तेव्हा आम्ही इथे आहोत.",
    ),
    "stale_summary": (
        "Sorry, that order summary is out of date. Could you please book again?",
        "क्षमा करें, वह ऑर्डर विवरण पुराना हो गया है। कृपया दोबारा बुक करें।",
        "क्षमस्व, तो ऑर्डर तपशील जुना झाला आहे. कृपया पुन्हा बुक करा.",
    ),
    "booked": (
        "✅ Thank you! Your order *{number}* is booked. The agency will confirm the final price.",
        "✅ धन्यवाद! आपका ऑर्डर *{number}* बुक हो गया है। एजेंसी अंतिम कीमत की पुष्टि करेगी।",
        "✅ धन्यवाद! आपली ऑर्डर *{number}* बुक झाली आहे. एजन्सी अंतिम किंमत कळवेल.",
    ),
    "inactive": (
        (
            "Sorry, your account is not active yet, so we cannot book here. Please contact "
            "the agency and we will be glad to help."
        ),
        (
            "क्षमा करें, आपका खाता अभी सक्रिय नहीं है, इसलिए यहाँ बुकिंग नहीं हो सकती। कृपया "
            "एजेंसी से संपर्क करें, हमें मदद करके खुशी होगी।"
        ),
        (
            "क्षमस्व, आपले खाते अजून सक्रिय नाही, त्यामुळे इथे बुकिंग होणार नाही. कृपया "
            "एजन्सीशी संपर्क साधा, आम्हाला मदत करायला आनंद होईल."
        ),
    ),
    "no_address": (
        (
            "Sorry, we do not have a delivery address for you yet. Please contact the agency "
            "to add it."
        ),
        ("क्षमा करें, आपका डिलीवरी पता अभी दर्ज नहीं है। कृपया पता जोड़ने के लिए एजेंसी से संपर्क करें।"),
        ("क्षमस्व, आपला डिलिव्हरी पत्ता अजून नोंदलेला नाही. कृपया तो नोंदवण्यासाठी एजन्सीशी संपर्क साधा."),
    ),
    "no_cylinders": (
        "Sorry, no cylinder is available to book right now. Please contact the agency.",
        "क्षमा करें, अभी बुकिंग के लिए कोई सिलेंडर उपलब्ध नहीं है। कृपया एजेंसी से संपर्क करें।",
        "क्षमस्व, सध्या बुकिंगसाठी सिलिंडर उपलब्ध नाही. कृपया एजन्सीशी संपर्क साधा.",
    ),
    "which_order": (
        "Which order would you like to choose?",
        "आप कौन सा ऑर्डर चुनना चाहेंगे?",
        "आपल्याला कोणती ऑर्डर निवडायची आहे?",
    ),
    "no_orders": (
        "You have no orders with us yet. We would be happy to book one for you.",
        "आपका अभी कोई ऑर्डर नहीं है। हमें आपके लिए बुक करके खुशी होगी।",
        "आपली अजून एकही ऑर्डर नाही. आपल्यासाठी बुक करायला आम्हाला आनंद होईल.",
    ),
    "no_open_orders": (
        "You have no open orders at the moment.",
        "फ़िलहाल आपका कोई चालू ऑर्डर नहीं है।",
        "सध्या आपली कोणतीही चालू ऑर्डर नाही.",
    ),
    "order_status": (
        (
            "Here are the details of your order *{number}*:\nStatus: {status}\nDelivery: "
            "{date}\n\nThank you for your patience."
        ),
        (
            "आपके ऑर्डर *{number}* का विवरण:\nस्थिति: {status}\nडिलीवरी: {date}\n\nधैर्य "
            "रखने के लिए धन्यवाद।"
        ),
        (
            "आपल्या ऑर्डर *{number}* चा तपशील:\nस्थिती: {status}\nडिलिव्हरी: {date}\n\nसंयम "
            "ठेवल्याबद्दल धन्यवाद."
        ),
    ),
    "driver": ("Driver: {driver}", "ड्राइवर: {driver}", "ड्रायव्हर: {driver}"),
    "confirm_cancel": (
        "Are you sure you would like to cancel order *{number}*?",
        "क्या आप वाकई ऑर्डर *{number}* रद्द करना चाहते हैं?",
        "आपल्याला खरोखर ऑर्डर *{number}* रद्द करायची आहे का?",
    ),
    "yes_cancel": ("Yes, cancel it", "हाँ, रद्द करें", "होय, रद्द करा"),
    "cancelled": (
        "Your order *{number}* has been cancelled. We hope to serve you again soon.",
        "आपका ऑर्डर *{number}* रद्द कर दिया गया है। आशा है जल्द ही फिर सेवा का मौका मिलेगा।",
        "आपली ऑर्डर *{number}* रद्द केली आहे. लवकरच पुन्हा सेवेची संधी मिळो.",
    ),
    "cancel_pending": (
        (
            "Your order is already on its way, so the agency needs to approve the "
            "cancellation. Thank you for your patience."
        ),
        ("आपका ऑर्डर रास्ते में है, इसलिए रद्द करने के लिए एजेंसी की मंज़ूरी चाहिए। धैर्य रखने के लिए धन्यवाद।"),
        ("आपली ऑर्डर वाटेत आहे, त्यामुळे रद्द करण्यासाठी एजन्सीची मंजुरी लागेल. संयम ठेवल्याबद्दल धन्यवाद."),
    ),
    "pay_link": (
        "Please pay ₹{amount} for order *{number}* using this link:\n{url}\n\nThank you!",
        "कृपया ऑर्डर *{number}* के लिए ₹{amount} इस लिंक से भरें:\n{url}\n\nधन्यवाद!",
        "कृपया ऑर्डर *{number}* साठी ₹{amount} या लिंकवरून भरा:\n{url}\n\nधन्यवाद!",
    ),
    "pay_unavailable": (
        "Sorry, online payment is not available for this order. You can kindly pay on delivery.",
        "क्षमा करें, इस ऑर्डर के लिए ऑनलाइन भुगतान उपलब्ध नहीं है। कृपया डिलीवरी पर भुगतान करें।",
        "क्षमस्व, या ऑर्डरसाठी ऑनलाइन पेमेंट उपलब्ध नाही. कृपया डिलिव्हरीवेळी पैसे द्या.",
    ),
    "which_problem": (
        "We are sorry for the trouble. What is the problem?",
        "असुविधा के लिए हमें खेद है। क्या समस्या है?",
        "गैरसोयीबद्दल क्षमस्व. काय समस्या आहे?",
    ),
    "late": ("Late delivery", "देर से डिलीवरी", "उशिरा डिलिव्हरी"),
    "damaged": ("Damaged cylinder", "खराब सिलेंडर", "खराब सिलिंडर"),
    "short": ("Less gas / weight", "गैस / वज़न कम", "गॅस / वजन कमी"),
    "billing": ("Billing problem", "बिल की समस्या", "बिलाची समस्या"),
    "driver_conduct": ("Driver behaviour", "ड्राइवर का व्यवहार", "ड्रायव्हरची वागणूक"),
    "other": ("Something else", "कुछ और", "इतर काही"),
    "describe": (
        "Please tell us what happened, in a few words.",
        "कृपया कुछ शब्दों में बताएँ कि क्या हुआ।",
        "कृपया काय झाले ते थोडक्यात सांगा.",
    ),
    "complaint_raised": (
        (
            "Thank you for telling us. Your complaint is registered and the agency will look "
            "into it. We are sorry for the inconvenience."
        ),
        ("बताने के लिए धन्यवाद। आपकी शिकायत दर्ज हो गई है और एजेंसी इसे देखेगी। असुविधा के लिए खेद है।"),
        "कळवल्याबद्दल धन्यवाद. आपली तक्रार नोंदवली आहे आणि एजन्सी ती पाहील. गैरसोयीबद्दल क्षमस्व.",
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
        ("⚠️ *गैस लीक*: रेगुलेटर बंद करें, दरवाज़े-खिड़कियाँ खोलें, स्विच और आग से बचें, और तुरंत *1906* पर फ़ोन करें।"),
        (
            "⚠️ *गॅस गळती*: रेग्युलेटर बंद करा, दारे-खिडक्या उघडा, बटणे आणि आग टाळा, आणि "
            "लगेच *1906* वर फोन करा."
        ),
    ),
    "staff_coming": (
        (
            "Certainly. A member of our team will reply to you here shortly. Thank you for "
            "your patience."
        ),
        "ज़रूर। हमारी टीम का कोई सदस्य जल्द ही आपको यहाँ जवाब देगा। धैर्य रखने के लिए धन्यवाद।",
        "नक्कीच. आमच्या टीममधील कोणीतरी लवकरच आपल्याला इथे उत्तर देईल. संयम ठेवल्याबद्दल धन्यवाद.",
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
