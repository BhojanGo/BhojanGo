"""What BhojanGo says, in every language a country lists in Markets (P15, round 5).

Voice (brand board): plain, specific, warm. Numbers over adjectives: say the
time, the amount, the name. Never blame the customer, the rider or the kitchen.
No emoji.

Each message has a push title and a body; SMS sends "BhojanGo: <body>" and
email wraps the same words in the brand layout. India SMS must use a
DLT-registered template per message and language: the key is
"<message>_<language>" (e.g. "order_picked_up_hi", "order_picked_up_ta") and its
variables are the placeholders below, in the order they appear
(MSG91_TEMPLATE_IDS maps keys to template ids; README "Messages" lists them).

Languages: shared/texts.py LANGUAGES (en, hi, te, ta, kn, mr, bn, es). English is
the source; the others are machine translations listed in
packages/i18n/REVIEW.md ("Backend messages"). ``python tools/i18n/check_locales.py``
(make ci-i18n) fails if a text lacks a language that a live country lists.

Stdlib, shared.texts and shared.money only: the CI check imports this file without the
worker's packages.
"""
import html
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from shared import design_tokens as T
from shared.money import format_money
from shared.texts import (
    INCIDENT_MESSAGES,
    LANGUAGES,
    fallback_name,
    language_for,
    preset_text,
)

__all__ = ["LANGUAGES", "language_for"]

# "Arriving around 8:24 PM." — omitted when there's no estimate.
ARRIVING = {
    "en": "Arriving around {eta}.",
    "hi": "लगभग {eta} तक पहुंचेगा।",
    "te": "సుమారు {eta}కి చేరుతుంది.",
    "ta": "சுமார் {eta}க்கு வந்து சேரும்.",
    "kn": "ಸುಮಾರು {eta}ಕ್ಕೆ ತಲುಪುತ್ತದೆ.",
    "mr": "साधारण {eta} पर्यंत पोहोचेल.",
    "bn": "আনুমানিক {eta}-এর মধ্যে পৌঁছাবে।",
    "es": "Llega alrededor de las {eta}.",
}

# Messages whose body is someone's own words (a quick message, B2): only the
# title is translated, and a preset quick message is shown in the reader's language.
VERBATIM = frozenset({"order_message"})

# (title, body) per message per language.
CATALOGUE: dict[str, dict[str, tuple[str, str]]] = {
    "order_placed": {
        "en": ("Order placed", "{restaurant} has your order {code}. We'll tell you when they start cooking."),
        "hi": ("ऑर्डर मिल गया", "{restaurant} को आपका ऑर्डर {code} मिल गया है। खाना बनना शुरू होते ही हम बताएंगे।"),
        "te": ("ఆర్డర్ అందింది", "{restaurant}కి మీ ఆర్డర్ {code} అందింది. వంట మొదలవగానే మీకు తెలియజేస్తాం."),
        "ta": ("ஆர்டர் பெறப்பட்டது", "{restaurant} உங்கள் ஆர்டர் {code}-ஐப் பெற்றுள்ளது. சமையல் தொடங்கியதும் தெரிவிப்போம்."),
        "kn": ("ಆರ್ಡರ್ ತಲುಪಿದೆ", "{restaurant}ಗೆ ನಿಮ್ಮ ಆರ್ಡರ್ {code} ತಲುಪಿದೆ. ಅಡುಗೆ ಶುರುವಾದ ತಕ್ಷಣ ತಿಳಿಸುತ್ತೇವೆ."),
        "mr": ("ऑर्डर मिळाली", "{restaurant} ला तुमची ऑर्डर {code} मिळाली आहे. स्वयंपाक सुरू होताच आम्ही कळवू."),
        "bn": ("অর্ডার পৌঁছেছে", "{restaurant} আপনার অর্ডার {code} পেয়েছে। রান্না শুরু হলেই আমরা জানাব।"),
        "es": ("Pedido recibido", "{restaurant} tiene tu pedido {code}. Te avisamos cuando empiecen a cocinar."),
    },
    "order_accepted": {
        "en": ("Order accepted", "{restaurant} accepted your order. {arriving}"),
        "hi": ("ऑर्डर स्वीकार हुआ", "{restaurant} ने आपका ऑर्डर स्वीकार कर लिया। {arriving}"),
        "te": ("ఆర్డర్ అంగీకరించారు", "{restaurant} మీ ఆర్డర్‌ను అంగీకరించింది. {arriving}"),
        "ta": ("ஆர்டர் ஏற்கப்பட்டது", "{restaurant} உங்கள் ஆர்டரை ஏற்றுக்கொண்டது. {arriving}"),
        "kn": ("ಆರ್ಡರ್ ಸ್ವೀಕರಿಸಲಾಗಿದೆ", "{restaurant} ನಿಮ್ಮ ಆರ್ಡರ್ ಸ್ವೀಕರಿಸಿದೆ. {arriving}"),
        "mr": ("ऑर्डर स्वीकारली", "{restaurant} ने तुमची ऑर्डर स्वीकारली. {arriving}"),
        "bn": ("অর্ডার গ্রহণ করা হয়েছে", "{restaurant} আপনার অর্ডার গ্রহণ করেছে। {arriving}"),
        "es": ("Pedido aceptado", "{restaurant} aceptó tu pedido. {arriving}"),
    },
    "order_preparing": {
        "en": ("Cooking now", "{restaurant} is cooking your order. {arriving}"),
        "hi": ("खाना बन रहा है", "{restaurant} आपका ऑर्डर बना रहा है। {arriving}"),
        "te": ("వంట జరుగుతోంది", "{restaurant} మీ ఆర్డర్‌ను వండుతోంది. {arriving}"),
        "ta": ("சமையல் நடக்கிறது", "{restaurant} உங்கள் ஆர்டரைச் சமைக்கிறது. {arriving}"),
        "kn": ("ಅಡುಗೆ ನಡೆಯುತ್ತಿದೆ", "{restaurant} ನಿಮ್ಮ ಆರ್ಡರ್ ಅಡುಗೆ ಮಾಡುತ್ತಿದೆ. {arriving}"),
        "mr": ("स्वयंपाक सुरू आहे", "{restaurant} तुमची ऑर्डर बनवत आहे. {arriving}"),
        "bn": ("রান্না চলছে", "{restaurant} আপনার অর্ডার রান্না করছে। {arriving}"),
        "es": ("Cocinando", "{restaurant} está cocinando tu pedido. {arriving}"),
    },
    "driver_assigned": {
        "en": ("Delivery partner on the way to the restaurant", "{rider} will bring your order from {restaurant}. {arriving}"),
        "hi": ("डिलीवरी पार्टनर तय हो गया", "{rider} {restaurant} से आपका ऑर्डर लाएंगे। {arriving}"),
        "te": ("డెలివరీ పార్ట్‌నర్ ఖరారయ్యారు", "{rider} {restaurant} నుండి మీ ఆర్డర్ తెస్తారు. {arriving}"),
        "ta": ("டெலிவரி பார்ட்னர் உறுதியானார்", "{rider} {restaurant}-இலிருந்து உங்கள் ஆர்டரைக் கொண்டு வருவார். {arriving}"),
        "kn": ("ಡೆಲಿವರಿ ಪಾರ್ಟ್ನರ್ ನಿಗದಿಯಾಗಿದ್ದಾರೆ", "{rider} {restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ ತರುತ್ತಾರೆ. {arriving}"),
        "mr": ("डिलिव्हरी पार्टनर ठरला", "{rider} {restaurant} मधून तुमची ऑर्डर आणतील. {arriving}"),
        "bn": ("ডেলিভারি পার্টনার ঠিক হয়েছে", "{rider} {restaurant} থেকে আপনার অর্ডার নিয়ে আসবেন। {arriving}"),
        "es": ("Repartidor en camino al restaurante", "{rider} llevará tu pedido de {restaurant}. {arriving}"),
    },
    "order_picked_up": {
        "en": ("On the way", "{rider} picked up your order and is heading to you. {arriving}"),
        "hi": ("रास्ते में है", "{rider} ने आपका ऑर्डर ले लिया है और आपके पास आ रहे हैं। {arriving}"),
        "te": ("దారిలో ఉంది", "{rider} మీ ఆర్డర్ తీసుకుని మీ వద్దకు వస్తున్నారు. {arriving}"),
        "ta": ("வழியில் உள்ளது", "{rider} உங்கள் ஆர்டரை எடுத்துக்கொண்டு உங்களிடம் வருகிறார். {arriving}"),
        "kn": ("ದಾರಿಯಲ್ಲಿದೆ", "{rider} ನಿಮ್ಮ ಆರ್ಡರ್ ತೆಗೆದುಕೊಂಡು ನಿಮ್ಮ ಬಳಿ ಬರುತ್ತಿದ್ದಾರೆ. {arriving}"),
        "mr": ("वाटेत आहे", "{rider} तुमची ऑर्डर घेऊन तुमच्याकडे येत आहेत. {arriving}"),
        "bn": ("পথে আছে", "{rider} আপনার অর্ডার নিয়ে আপনার কাছে আসছেন। {arriving}"),
        "es": ("En camino", "{rider} recogió tu pedido y va hacia ti. {arriving}"),
    },
    # R32: a pickup order is ready: the customer shows {pin} at the counter
    "order_ready_for_pickup": {
        "en": ("Ready for pickup", "Your order from {restaurant} is ready. Show pickup code {pin} at the counter."),
        "hi": ("पिकअप के लिए तैयार", "{restaurant} से आपका ऑर्डर तैयार है। काउंटर पर पिकअप कोड {pin} दिखाएं।"),
        "te": ("పికప్‌కు సిద్ధం", "{restaurant} నుండి మీ ఆర్డర్ సిద్ధంగా ఉంది. కౌంటర్ వద్ద పికప్ కోడ్ {pin} చూపించండి."),
        "ta": ("பிக்கப்பிற்குத் தயார்", "{restaurant}-இலிருந்து உங்கள் ஆர்டர் தயார். கவுண்டரில் பிக்கப் குறியீடு {pin} காட்டுங்கள்."),
        "kn": ("ಪಿಕಪ್‌ಗೆ ಸಿದ್ಧ", "{restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ ಸಿದ್ಧವಾಗಿದೆ. ಕೌಂಟರ್‌ನಲ್ಲಿ ಪಿಕಪ್ ಕೋಡ್ {pin} ತೋರಿಸಿ."),
        "mr": ("पिकअपसाठी तयार", "{restaurant} मधील तुमची ऑर्डर तयार आहे. काउंटरवर पिकअप कोड {pin} दाखवा."),
        "bn": ("পিকআপের জন্য তৈরি", "{restaurant} থেকে আপনার অর্ডার তৈরি। কাউন্টারে পিকআপ কোড {pin} দেখান।"),
        "es": ("Listo para recoger", "Tu pedido de {restaurant} está listo. Muestra el código de recogida {pin} en el mostrador."),
    },
    "order_collected": {
        "en": ("Picked up", "You collected your order from {restaurant}. Enjoy your meal."),
        "hi": ("ले लिया गया", "आपने {restaurant} से अपना ऑर्डर ले लिया। खाने का आनंद लें।"),
        "te": ("తీసుకున్నారు", "మీరు {restaurant} నుండి మీ ఆర్డర్ తీసుకున్నారు. హాయిగా ఆస్వాదించండి."),
        "ta": ("பெற்றுக்கொண்டீர்கள்", "{restaurant}-இலிருந்து உங்கள் ஆர்டரைப் பெற்றுக்கொண்டீர்கள். சுவைத்து மகிழுங்கள்."),
        "kn": ("ಪಡೆದಿದ್ದೀರಿ", "ನೀವು {restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ ಪಡೆದಿದ್ದೀರಿ. ಊಟವನ್ನು ಆನಂದಿಸಿ."),
        "mr": ("घेतली", "तुम्ही {restaurant} मधून तुमची ऑर्डर घेतली. जेवणाचा आनंद घ्या."),
        "bn": ("নিয়ে নিয়েছেন", "আপনি {restaurant} থেকে আপনার অর্ডার নিয়ে নিয়েছেন। খাবার উপভোগ করুন।"),
        "es": ("Recogido", "Recogiste tu pedido de {restaurant}. Buen provecho."),
    },
    "order_almost_there": {
        "en": ("Almost there", "{rider} is a couple of minutes away with your order from {restaurant}."),
        "hi": ("बस पहुंचने वाले हैं", "{rider} {restaurant} से आपका ऑर्डर लेकर बस कुछ मिनट दूर हैं।"),
        "te": ("దాదాపు వచ్చేశారు", "{rider} {restaurant} నుండి మీ ఆర్డర్‌తో కొన్ని నిమిషాల దూరంలో ఉన్నారు."),
        "ta": ("கிட்டத்தட்ட வந்துவிட்டார்", "{restaurant}-இலிருந்து உங்கள் ஆர்டருடன் {rider} இரண்டு நிமிடத் தொலைவில் இருக்கிறார்."),
        "kn": ("ಬಹುತೇಕ ತಲುಪಿದ್ದಾರೆ", "{restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್‌ನೊಂದಿಗೆ {rider} ಎರಡು ನಿಮಿಷದ ದೂರದಲ್ಲಿದ್ದಾರೆ."),
        "mr": ("जवळजवळ पोहोचले", "{rider} {restaurant} मधील तुमची ऑर्डर घेऊन फक्त काही मिनिटांच्या अंतरावर आहेत."),
        "bn": ("প্রায় পৌঁছে গেছেন", "{rider} {restaurant} থেকে আপনার অর্ডার নিয়ে আর মাত্র কয়েক মিনিট দূরে।"),
        "es": ("Ya casi llega", "{rider} está a un par de minutos con tu pedido de {restaurant}."),
    },
    "order_message": {
        "en": ("Message from {name}", "{text}"),
        "hi": ("{name} का संदेश", "{text}"),
        "te": ("{name} నుండి సందేశం", "{text}"),
        "ta": ("{name} அனுப்பிய செய்தி", "{text}"),
        "kn": ("{name} ಅವರಿಂದ ಸಂದೇಶ", "{text}"),
        "mr": ("{name} यांचा संदेश", "{text}"),
        "bn": ("{name}-এর বার্তা", "{text}"),
        "es": ("Mensaje de {name}", "{text}"),
    },
    "order_delivered": {
        "en": ("Delivered", "Your order from {restaurant} is here. Enjoy your meal."),
        "hi": ("डिलीवर हो गया", "{restaurant} से आपका ऑर्डर पहुंच गया है। खाने का आनंद लें।"),
        "te": ("డెలివరీ అయింది", "{restaurant} నుండి మీ ఆర్డర్ చేరింది. హాయిగా ఆస్వాదించండి."),
        "ta": ("டெலிவரி செய்யப்பட்டது", "{restaurant}-இலிருந்து உங்கள் ஆர்டர் வந்துவிட்டது. சுவைத்து மகிழுங்கள்."),
        "kn": ("ಡೆಲಿವರಿ ಆಗಿದೆ", "{restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ ತಲುಪಿದೆ. ಊಟವನ್ನು ಆನಂದಿಸಿ."),
        "mr": ("डिलिव्हर झाली", "{restaurant} मधून तुमची ऑर्डर पोहोचली आहे. जेवणाचा आनंद घ्या."),
        "bn": ("ডেলিভারি হয়েছে", "{restaurant} থেকে আপনার অর্ডার পৌঁছে গেছে। খাবার উপভোগ করুন।"),
        "es": ("Entregado", "Tu pedido de {restaurant} ya llegó. Buen provecho."),
    },
    "order_cancelled_refunded": {
        "en": ("Order cancelled", "Your order {code} from {restaurant} was cancelled. {refund} is on its way back to you; banks usually take 5–7 days."),
        "hi": ("ऑर्डर रद्द हुआ", "{restaurant} से आपका ऑर्डर {code} रद्द हो गया। {refund} आपको वापस भेजे जा रहे हैं; बैंक में आमतौर पर 5–7 दिन लगते हैं।"),
        "te": ("ఆర్డర్ రద్దయింది", "{restaurant} నుండి మీ ఆర్డర్ {code} రద్దయింది. {refund} మీకు తిరిగి పంపుతున్నాం; బ్యాంకుకు సాధారణంగా 5–7 రోజులు పడుతుంది."),
        "ta": ("ஆர்டர் ரத்தானது", "{restaurant} ஆர்டர் {code} ரத்தானது. {refund} திருப்பி அனுப்பப்படுகிறது; வங்கிகள் பொதுவாக 5–7 நாட்கள் எடுக்கும்."),
        "kn": ("ಆರ್ಡರ್ ರದ್ದಾಗಿದೆ", "{restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ {code} ರದ್ದಾಗಿದೆ. {refund} ಹಿಂದಿರುಗಿಸಲಾಗುತ್ತಿದೆ; ಬ್ಯಾಂಕ್‌ಗಳು ಸಾಮಾನ್ಯವಾಗಿ 5–7 ದಿನ ತೆಗೆದುಕೊಳ್ಳುತ್ತವೆ."),
        "mr": ("ऑर्डर रद्द झाली", "{restaurant} मधील तुमची ऑर्डर {code} रद्द झाली. {refund} तुम्हाला परत पाठवले जात आहेत; बँकांना साधारणपणे 5–7 दिवस लागतात."),
        "bn": ("অর্ডার বাতিল হয়েছে", "{restaurant} থেকে আপনার অর্ডার {code} বাতিল হয়েছে। {refund} আপনাকে ফেরত পাঠানো হচ্ছে; ব্যাংকে সাধারণত ৫–৭ দিন লাগে।"),
        "es": ("Pedido cancelado", "Tu pedido {code} de {restaurant} se canceló. Te estamos devolviendo {refund}; los bancos suelen tardar de 5 a 7 días."),
    },
    "order_cancelled_unpaid": {
        "en": ("Order cancelled", "Your order {code} from {restaurant} was cancelled. You have not been charged."),
        "hi": ("ऑर्डर रद्द हुआ", "{restaurant} से आपका ऑर्डर {code} रद्द हो गया। आपसे कोई पैसा नहीं लिया गया।"),
        "te": ("ఆర్డర్ రద్దయింది", "{restaurant} నుండి మీ ఆర్డర్ {code} రద్దయింది. మీ నుండి డబ్బు తీసుకోలేదు."),
        "ta": ("ஆர்டர் ரத்தானது", "{restaurant} ஆர்டர் {code} ரத்தானது. உங்களிடம் கட்டணம் எதுவும் வசூலிக்கப்படவில்லை."),
        "kn": ("ಆರ್ಡರ್ ರದ್ದಾಗಿದೆ", "{restaurant}ನಿಂದ ನಿಮ್ಮ ಆರ್ಡರ್ {code} ರದ್ದಾಗಿದೆ. ನಿಮ್ಮಿಂದ ಯಾವುದೇ ಹಣ ಪಡೆದಿಲ್ಲ."),
        "mr": ("ऑर्डर रद्द झाली", "{restaurant} मधील तुमची ऑर्डर {code} रद्द झाली. तुमच्याकडून कोणतेही पैसे घेतलेले नाहीत."),
        "bn": ("অর্ডার বাতিল হয়েছে", "{restaurant} থেকে আপনার অর্ডার {code} বাতিল হয়েছে। আপনার কাছ থেকে কোনো টাকা নেওয়া হয়নি।"),
        "es": ("Pedido cancelado", "Tu pedido {code} de {restaurant} se canceló. No se te cobró nada."),
    },
    "payment_failed": {
        "en": ("Payment didn't go through", "Payment didn't go through. You have not been charged. Your order {code} is held for a few minutes; try again in the app."),
        "hi": ("भुगतान नहीं हुआ", "भुगतान नहीं हो पाया। आपसे पैसा नहीं लिया गया। आपका ऑर्डर {code} कुछ मिनट के लिए रखा है; ऐप में फिर से कोशिश करें।"),
        "te": ("చెల్లింపు జరగలేదు", "చెల్లింపు జరగలేదు. మీ నుండి డబ్బు తీసుకోలేదు. మీ ఆర్డర్ {code} కొన్ని నిమిషాలు ఉంచాం; యాప్‌లో మళ్లీ ప్రయత్నించండి."),
        "ta": ("பணம் செலுத்தப்படவில்லை", "பணம் செலுத்தப்படவில்லை, கட்டணம் வசூலிக்கப்படவில்லை. ஆர்டர் {code} சில நிமிடங்கள் வைக்கப்பட்டுள்ளது; ஆப்பில் மீண்டும் முயலுங்கள்."),
        "kn": ("ಪಾವತಿ ಆಗಲಿಲ್ಲ", "ಪಾವತಿ ಆಗಲಿಲ್ಲ. ನಿಮ್ಮಿಂದ ಹಣ ಪಡೆದಿಲ್ಲ. ನಿಮ್ಮ ಆರ್ಡರ್ {code} ಕೆಲವು ನಿಮಿಷ ಕಾಯ್ದಿರಿಸಲಾಗಿದೆ; ಆ್ಯಪ್‌ನಲ್ಲಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ."),
        "mr": ("पेमेंट झाले नाही", "पेमेंट झाले नाही. तुमच्याकडून पैसे घेतलेले नाहीत. तुमची ऑर्डर {code} काही मिनिटांसाठी राखून ठेवली आहे; ॲपमध्ये पुन्हा प्रयत्न करा."),
        "bn": ("পেমেন্ট হয়নি", "পেমেন্ট হয়নি। আপনার কাছ থেকে টাকা নেওয়া হয়নি। আপনার অর্ডার {code} কয়েক মিনিট রাখা আছে; অ্যাপে আবার চেষ্টা করুন।"),
        "es": ("No se pudo cobrar", "No se pudo procesar el pago. No se te cobró nada. Guardamos tu pedido {code} unos minutos; vuelve a intentarlo en la app."),
    },
    "refund_items": {
        "en": ("Refund sent", "{amount} refunded for order {code}. Banks usually take 5–7 days."),
        "hi": ("रिफंड भेजा गया", "ऑर्डर {code} के लिए {amount} रिफंड किए गए। बैंक में आमतौर पर 5–7 दिन लगते हैं।"),
        "te": ("రిఫండ్ పంపాం", "ఆర్డర్ {code}కి {amount} రిఫండ్ చేశాం. బ్యాంకుకు సాధారణంగా 5–7 రోజులు పడుతుంది."),
        "ta": ("ரீஃபண்ட் அனுப்பப்பட்டது", "ஆர்டர் {code}-க்கு {amount} ரீஃபண்ட் செய்யப்பட்டது. வங்கிகள் பொதுவாக 5–7 நாட்கள் எடுக்கும்."),
        "kn": ("ರೀಫಂಡ್ ಕಳುಹಿಸಲಾಗಿದೆ", "ಆರ್ಡರ್ {code}ಗೆ {amount} ರೀಫಂಡ್ ಮಾಡಲಾಗಿದೆ. ಬ್ಯಾಂಕ್‌ಗಳು ಸಾಮಾನ್ಯವಾಗಿ 5–7 ದಿನ ತೆಗೆದುಕೊಳ್ಳುತ್ತವೆ."),
        "mr": ("रिफंड पाठवला", "ऑर्डर {code} साठी {amount} रिफंड केले. बँकांना साधारणपणे 5–7 दिवस लागतात."),
        "bn": ("রিফান্ড পাঠানো হয়েছে", "অর্ডার {code}-এর জন্য {amount} রিফান্ড করা হয়েছে। ব্যাংকে সাধারণত ৫–৭ দিন লাগে।"),
        "es": ("Reembolso enviado", "Reembolsamos {amount} del pedido {code}. Los bancos suelen tardar de 5 a 7 días."),
    },
    "partner_new_order": {
        "en": ("New order {code}", "{items}, {total}. Accept by {accept_by}."),
        "hi": ("नया ऑर्डर {code}", "{items}, {total}। {accept_by} तक स्वीकार करें।"),
        "te": ("కొత్త ఆర్డర్ {code}", "{items}, {total}. {accept_by} లోపు అంగీకరించండి."),
        "ta": ("புதிய ஆர்டர் {code}", "{items}, {total}. {accept_by}-க்குள் ஏற்றுக்கொள்ளுங்கள்."),
        "kn": ("ಹೊಸ ಆರ್ಡರ್ {code}", "{items}, {total}. {accept_by} ಒಳಗೆ ಸ್ವೀಕರಿಸಿ."),
        "mr": ("नवीन ऑर्डर {code}", "{items}, {total}. {accept_by} पर्यंत स्वीकारा."),
        "bn": ("নতুন অর্ডার {code}", "{items}, {total}। {accept_by}-এর মধ্যে গ্রহণ করুন।"),
        "es": ("Nuevo pedido {code}", "{items}, {total}. Acéptalo antes de las {accept_by}."),
    },
    "payout_paid": {
        "en": ("Payout sent", "{amount} sent to your bank account for {period}."),
        "hi": ("भुगतान भेजा गया", "{period} के लिए {amount} आपके बैंक खाते में भेजे गए।"),
        "te": ("చెల్లింపు పంపాం", "{period}కి {amount} మీ బ్యాంక్ ఖాతాకు పంపాం."),
        "ta": ("பணம் அனுப்பப்பட்டது", "{period}-க்கான {amount} உங்கள் வங்கிக் கணக்குக்கு அனுப்பப்பட்டது."),
        "kn": ("ಪಾವತಿ ಕಳುಹಿಸಲಾಗಿದೆ", "{period}ಗಾಗಿ {amount} ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ ಕಳುಹಿಸಲಾಗಿದೆ."),
        "mr": ("पेआउट पाठवले", "{period} साठी {amount} तुमच्या बँक खात्यात पाठवले."),
        "bn": ("পেআউট পাঠানো হয়েছে", "{period}-এর জন্য {amount} আপনার ব্যাংক অ্যাকাউন্টে পাঠানো হয়েছে।"),
        "es": ("Pago enviado", "Enviamos {amount} a tu cuenta bancaria por {period}."),
    },
    # R39: catalog/service/permits.py remind_expiring
    "rider_offer": {  # R59: a new offer reaches a delivery partner whose app is in the background or closed
        "en": ("New delivery offer", "{restaurant}: open BhojanGo Delivery to accept within {seconds} seconds."),
        "hi": ("नया डिलीवरी ऑफ़र", "{restaurant}: {seconds} सेकंड में स्वीकार करने के लिए BhojanGo Delivery खोलें।"),
        "te": ("కొత్త డెలివరీ ఆఫర్", "{restaurant}: {seconds} సెకన్లలో అంగీకరించడానికి BhojanGo Delivery తెరవండి."),
        "ta": ("புதிய டெலிவரி ஆஃபர்", "{restaurant}: {seconds} வினாடிகளில் ஏற்க BhojanGo Delivery-ஐத் திறக்கவும்."),
        "kn": ("ಹೊಸ ಡೆಲಿವರಿ ಆಫರ್", "{restaurant}: {seconds} ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಒಪ್ಪಿಕೊಳ್ಳಲು BhojanGo Delivery ತೆರೆಯಿರಿ."),
        "mr": ("नवीन डिलिव्हरी ऑफर", "{restaurant}: {seconds} सेकंदांत स्वीकारण्यासाठी BhojanGo Delivery उघडा."),
        "bn": ("নতুন ডেলিভারি অফার", "{restaurant}: {seconds} সেকেন্ডের মধ্যে গ্রহণ করতে BhojanGo Delivery খুলুন।"),
        "es": ("Nueva oferta de entrega", "{restaurant}: abre BhojanGo Delivery para aceptarla en {seconds} segundos."),
    },
    "rider_set_offline": {  # R49
        "en": ("You've been set offline", "We haven't had your location for {minutes} minutes, so you won't get offers. Open BhojanGo Delivery and go online when you're ready."),
        "hi": ("आपको ऑफ़लाइन कर दिया गया है", "{minutes} मिनट से हमें आपकी लोकेशन नहीं मिली, इसलिए आपको ऑफ़र नहीं मिलेंगे। तैयार हों तो BhojanGo Delivery खोलें और ऑनलाइन जाएँ।"),
        "te": ("మిమ్మల్ని ఆఫ్‌లైన్ చేశాం", "{minutes} నిమిషాలుగా మీ లొకేషన్ రాలేదు, కాబట్టి మీకు ఆఫర్లు రావు. సిద్ధంగా ఉన్నప్పుడు BhojanGo Delivery తెరిచి ఆన్‌లైన్‌కి వెళ్లండి."),
        "ta": ("உங்களை ஆஃப்லைனாக்கியுள்ளோம்", "{minutes} நிமிடங்களாக உங்கள் இருப்பிடம் வரவில்லை, எனவே உங்களுக்கு ஆஃபர்கள் வராது. தயாரானதும் BhojanGo Delivery-ஐத் திறந்து ஆன்லைனுக்குச் செல்லுங்கள்."),
        "kn": ("ನಿಮ್ಮನ್ನು ಆಫ್‌ಲೈನ್ ಮಾಡಲಾಗಿದೆ", "{minutes} ನಿಮಿಷಗಳಿಂದ ನಿಮ್ಮ ಸ್ಥಳ ಬಂದಿಲ್ಲ, ಹಾಗಾಗಿ ನಿಮಗೆ ಆಫರ್‌ಗಳು ಬರುವುದಿಲ್ಲ. ಸಿದ್ಧರಾದಾಗ BhojanGo Delivery ತೆರೆದು ಆನ್‌ಲೈನ್‌ಗೆ ಹೋಗಿ."),
        "mr": ("तुम्हाला ऑफलाइन केले आहे", "{minutes} मिनिटांपासून तुमचे लोकेशन मिळाले नाही, म्हणून तुम्हाला ऑफर मिळणार नाहीत. तयार असाल तेव्हा BhojanGo Delivery उघडा आणि ऑनलाइन जा."),
        "bn": ("আপনাকে অফলাইন করা হয়েছে", "{minutes} মিনিট ধরে আপনার লোকেশন পাইনি, তাই আপনি অফার পাবেন না। তৈরি হলে BhojanGo Delivery খুলে অনলাইন হন।"),
        "es": ("Te pusimos fuera de línea", "No recibimos tu ubicación durante {minutes} minutos, así que no te llegarán ofertas. Abre BhojanGo Delivery y conéctate cuando estés listo."),
    },
    "permit_expiring": {
        "en": ("Renew your food permit", "The food permit for {restaurant} expires on {date}. Add the renewed permit in the BhojanGo Restaurant app before then, or your listing pauses."),
        "hi": ("अपना फ़ूड परमिट रिन्यू करें", "{restaurant} का फ़ूड परमिट {date} को खत्म हो रहा है। उससे पहले BhojanGo Restaurant ऐप में नया परमिट जोड़ें, नहीं तो आपकी लिस्टिंग रुक जाएगी।"),
        "te": ("మీ ఫుడ్ పర్మిట్‌ను రెన్యూ చేయండి", "{restaurant} ఫుడ్ పర్మిట్ {date}న ముగుస్తుంది. ఆలోపు BhojanGo Restaurant యాప్‌లో కొత్త పర్మిట్ జోడించండి, లేకపోతే మీ లిస్టింగ్ ఆగిపోతుంది."),
        "ta": ("உங்கள் உணவு அனுமதியைப் புதுப்பிக்கவும்", "{restaurant}-இன் உணவு அனுமதி {date} அன்று முடிகிறது. அதற்கு முன் BhojanGo Restaurant செயலியில் புதிய அனுமதியைச் சேர்க்கவும், இல்லையெனில் உங்கள் பட்டியல் நிறுத்தப்படும்."),
        "kn": ("ನಿಮ್ಮ ಆಹಾರ ಪರವಾನಗಿ ನವೀಕರಿಸಿ", "{restaurant} ಆಹಾರ ಪರವಾನಗಿ {date} ರಂದು ಮುಗಿಯುತ್ತದೆ. ಅದಕ್ಕೂ ಮೊದಲು BhojanGo Restaurant ಆ್ಯಪ್‌ನಲ್ಲಿ ಹೊಸ ಪರವಾನಗಿ ಸೇರಿಸಿ, ಇಲ್ಲದಿದ್ದರೆ ನಿಮ್ಮ ಪಟ್ಟಿ ನಿಲ್ಲುತ್ತದೆ."),
        "mr": ("तुमचा फूड परमिट नूतनीकरण करा", "{restaurant} चा फूड परमिट {date} रोजी संपतो. त्याआधी BhojanGo Restaurant ॲपमध्ये नवीन परमिट जोडा, नाहीतर तुमची लिस्टिंग थांबेल."),
        "bn": ("আপনার ফুড পারমিট নবায়ন করুন", "{restaurant}-এর ফুড পারমিট {date}-এ শেষ হচ্ছে। তার আগে BhojanGo Restaurant অ্যাপে নতুন পারমিট যোগ করুন, নইলে আপনার লিস্টিং বন্ধ থাকবে।"),
        "es": ("Renueva tu permiso de alimentos", "El permiso de alimentos de {restaurant} vence el {date}. Agrega el permiso renovado en la app BhojanGo Restaurant antes de esa fecha o tu restaurante se pausará."),
    },
    "restaurant_approved": {  # R86
        "en": ("Your restaurant is approved", "{restaurant} is live. Open the BhojanGo Restaurant app to take orders."),
        "hi": ("आपका रेस्टोरेंट मंज़ूर हो गया", "{restaurant} अब लाइव है। ऑर्डर लेने के लिए BhojanGo Restaurant ऐप खोलें।"),
        "te": ("మీ రెస్టారెంట్ ఆమోదం పొందింది", "{restaurant} ఇప్పుడు లైవ్‌లో ఉంది. ఆర్డర్లు తీసుకోవడానికి BhojanGo Restaurant యాప్ తెరవండి."),
        "ta": ("உங்கள் உணவகம் அங்கீகரிக்கப்பட்டது", "{restaurant} இப்போது நேரலையில் உள்ளது. ஆர்டர்களைப் பெற BhojanGo Restaurant செயலியைத் திறக்கவும்."),
        "kn": ("ನಿಮ್ಮ ರೆಸ್ಟೋರೆಂಟ್ ಅನುಮೋದನೆಗೊಂಡಿದೆ", "{restaurant} ಈಗ ಲೈವ್ ಆಗಿದೆ. ಆರ್ಡರ್ ಸ್ವೀಕರಿಸಲು BhojanGo Restaurant ಆ್ಯಪ್ ತೆರೆಯಿರಿ."),
        "mr": ("तुमचे रेस्टॉरंट मंजूर झाले", "{restaurant} आता लाइव्ह आहे. ऑर्डर घेण्यासाठी BhojanGo Restaurant ॲप उघडा."),
        "bn": ("আপনার রেস্তোরাঁ অনুমোদিত হয়েছে", "{restaurant} এখন চালু। অর্ডার নিতে BhojanGo Restaurant অ্যাপ খুলুন।"),
        "es": ("Tu restaurante fue aprobado", "{restaurant} ya está activo. Abre la app BhojanGo Restaurant para recibir pedidos."),
    },
    "restaurant_changes": {  # R86
        "en": ("Please fix your application", "{restaurant}: {note} Open the BhojanGo Restaurant app or the website, fix it and send it again."),
        "hi": ("अपना आवेदन ठीक करें", "{restaurant}: {note} BhojanGo Restaurant ऐप या वेबसाइट खोलें, ठीक करें और दोबारा भेजें।"),
        "te": ("మీ దరఖాస్తును సరిచేయండి", "{restaurant}: {note} BhojanGo Restaurant యాప్ లేదా వెబ్‌సైట్ తెరిచి, సరిచేసి మళ్లీ పంపండి."),
        "ta": ("உங்கள் விண்ணப்பத்தைச் சரிசெய்யவும்", "{restaurant}: {note} BhojanGo Restaurant செயலி அல்லது இணையதளத்தைத் திறந்து, சரிசெய்து மீண்டும் அனுப்பவும்."),
        "kn": ("ನಿಮ್ಮ ಅರ್ಜಿಯನ್ನು ಸರಿಪಡಿಸಿ", "{restaurant}: {note} BhojanGo Restaurant ಆ್ಯಪ್ ಅಥವಾ ವೆಬ್‌ಸೈಟ್ ತೆರೆದು, ಸರಿಪಡಿಸಿ ಮತ್ತೆ ಕಳುಹಿಸಿ."),
        "mr": ("तुमचा अर्ज दुरुस्त करा", "{restaurant}: {note} BhojanGo Restaurant ॲप किंवा वेबसाइट उघडा, दुरुस्त करा आणि पुन्हा पाठवा."),
        "bn": ("আপনার আবেদন ঠিক করুন", "{restaurant}: {note} BhojanGo Restaurant অ্যাপ বা ওয়েবসাইট খুলে ঠিক করে আবার পাঠান।"),
        "es": ("Corrige tu solicitud", "{restaurant}: {note} Abre la app BhojanGo Restaurant o el sitio web, corrígela y envíala de nuevo."),
    },
    "restaurant_rejected": {  # R86
        "en": ("Your application wasn't approved", "{restaurant}: {note} Contact BhojanGo support if you have questions."),
        "hi": ("आपका आवेदन मंज़ूर नहीं हुआ", "{restaurant}: {note} कोई सवाल हो तो BhojanGo सहायता से संपर्क करें।"),
        "te": ("మీ దరఖాస్తు ఆమోదం పొందలేదు", "{restaurant}: {note} ప్రశ్నలుంటే BhojanGo సహాయాన్ని సంప్రదించండి."),
        "ta": ("உங்கள் விண்ணப்பம் ஏற்கப்படவில்லை", "{restaurant}: {note} கேள்விகள் இருந்தால் BhojanGo உதவியைத் தொடர்பு கொள்ளவும்."),
        "kn": ("ನಿಮ್ಮ ಅರ್ಜಿ ಅನುಮೋದನೆಗೊಂಡಿಲ್ಲ", "{restaurant}: {note} ಪ್ರಶ್ನೆಗಳಿದ್ದರೆ BhojanGo ಸಹಾಯವನ್ನು ಸಂಪರ್ಕಿಸಿ."),
        "mr": ("तुमचा अर्ज मंजूर झाला नाही", "{restaurant}: {note} प्रश्न असल्यास BhojanGo मदतीशी संपर्क साधा."),
        "bn": ("আপনার আবেদন অনুমোদিত হয়নি", "{restaurant}: {note} প্রশ্ন থাকলে BhojanGo সহায়তার সঙ্গে যোগাযোগ করুন।"),
        "es": ("Tu solicitud no fue aprobada", "{restaurant}: {note} Si tienes preguntas, contacta al soporte de BhojanGo."),
    },
    "rider_document_approved": {  # R86
        "en": ("Document approved", "Your {document} was approved."),
        "hi": ("दस्तावेज़ मंज़ूर", "आपका {document} मंज़ूर हो गया।"),
        "te": ("పత్రం ఆమోదించబడింది", "మీ {document} ఆమోదించబడింది."),
        "ta": ("ஆவணம் ஏற்கப்பட்டது", "உங்கள் {document} ஏற்கப்பட்டது."),
        "kn": ("ದಾಖಲೆ ಅನುಮೋದನೆಗೊಂಡಿದೆ", "ನಿಮ್ಮ {document} ಅನುಮೋದನೆಗೊಂಡಿದೆ."),
        "mr": ("कागदपत्र मंजूर", "तुमचे {document} मंजूर झाले."),
        "bn": ("নথি অনুমোদিত", "আপনার {document} অনুমোদিত হয়েছে।"),
        "es": ("Documento aprobado", "Tu {document} fue aprobado."),
    },
    "rider_document_rejected": {  # R86
        "en": ("Please send a document again", "Your {document} needs a fix: {note}"),
        "hi": ("एक दस्तावेज़ दोबारा भेजें", "आपके {document} में सुधार चाहिए: {note}"),
        "te": ("ఒక పత్రాన్ని మళ్లీ పంపండి", "మీ {document}లో సవరణ అవసరం: {note}"),
        "ta": ("ஓர் ஆவணத்தை மீண்டும் அனுப்பவும்", "உங்கள் {document} திருத்தப்பட வேண்டும்: {note}"),
        "kn": ("ದಾಖಲೆಯನ್ನು ಮತ್ತೆ ಕಳುಹಿಸಿ", "ನಿಮ್ಮ {document}ನಲ್ಲಿ ತಿದ್ದುಪಡಿ ಬೇಕು: {note}"),
        "mr": ("एक कागदपत्र पुन्हा पाठवा", "तुमच्या {document} मध्ये दुरुस्ती हवी: {note}"),
        "bn": ("একটি নথি আবার পাঠান", "আপনার {document}-এ সংশোধন দরকার: {note}"),
        "es": ("Envía un documento de nuevo", "Tu {document} necesita un cambio: {note}"),
    },
    "rider_approved": {  # R86
        "en": ("You're approved", "All your documents are approved. Open BhojanGo Delivery and go online."),
        "hi": ("आपको मंज़ूरी मिल गई", "आपके सभी दस्तावेज़ मंज़ूर हो गए। BhojanGo Delivery खोलें और ऑनलाइन जाएं।"),
        "te": ("మీకు ఆమోదం లభించింది", "మీ పత్రాలన్నీ ఆమోదించబడ్డాయి. BhojanGo Delivery తెరిచి ఆన్‌లైన్‌లోకి రండి."),
        "ta": ("நீங்கள் அங்கீகரிக்கப்பட்டீர்கள்", "உங்கள் எல்லா ஆவணங்களும் ஏற்கப்பட்டன. BhojanGo Delivery-ஐத் திறந்து ஆன்லைனுக்கு வாருங்கள்."),
        "kn": ("ನಿಮಗೆ ಅನುಮೋದನೆ ಸಿಕ್ಕಿದೆ", "ನಿಮ್ಮ ಎಲ್ಲಾ ದಾಖಲೆಗಳು ಅನುಮೋದನೆಗೊಂಡಿವೆ. BhojanGo Delivery ತೆರೆದು ಆನ್‌ಲೈನ್‌ಗೆ ಬನ್ನಿ."),
        "mr": ("तुम्हाला मंजुरी मिळाली", "तुमची सर्व कागदपत्रे मंजूर झाली. BhojanGo Delivery उघडा आणि ऑनलाइन व्हा."),
        "bn": ("আপনি অনুমোদিত হয়েছেন", "আপনার সব নথি অনুমোদিত হয়েছে। BhojanGo Delivery খুলে অনলাইনে আসুন।"),
        "es": ("Estás aprobado", "Todos tus documentos fueron aprobados. Abre BhojanGo Delivery y conéctate."),
    },
    "payout_setup": {
        "en": ("Set up your payouts", "Add your bank details so we can pay you each week. Open this link to finish (it works for 7 days): {link}"),
        "hi": ("अपने पेआउट सेट करें", "अपने बैंक विवरण जोड़ें ताकि हम आपको हर हफ़्ते भुगतान कर सकें। पूरा करने के लिए यह लिंक खोलें (7 दिन तक चलेगा): {link}"),
        "te": ("మీ చెల్లింపులను సెటప్ చేయండి", "ప్రతి వారం మీకు చెల్లించడానికి మీ బ్యాంక్ వివరాలు జోడించండి. పూర్తి చేయడానికి ఈ లింక్ తెరవండి (7 రోజులు పని చేస్తుంది): {link}"),
        "ta": ("உங்கள் பணப் பெறுதலை அமைக்கவும்", "ஒவ்வொரு வாரமும் உங்களுக்குப் பணம் அனுப்ப உங்கள் வங்கி விவரங்களைச் சேர்க்கவும். முடிக்க இந்த இணைப்பைத் திறக்கவும் (7 நாட்கள் வேலை செய்யும்): {link}"),
        "kn": ("ನಿಮ್ಮ ಪಾವತಿಗಳನ್ನು ಹೊಂದಿಸಿ", "ಪ್ರತಿ ವಾರ ನಿಮಗೆ ಪಾವತಿಸಲು ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ವಿವರಗಳನ್ನು ಸೇರಿಸಿ. ಮುಗಿಸಲು ಈ ಲಿಂಕ್ ತೆರೆಯಿರಿ (7 ದಿನ ಕೆಲಸ ಮಾಡುತ್ತದೆ): {link}"),
        "mr": ("तुमचे पेआउट सेट करा", "दर आठवड्याला पैसे पाठवण्यासाठी तुमचे बँक तपशील जोडा. पूर्ण करण्यासाठी ही लिंक उघडा (7 दिवस चालेल): {link}"),
        "bn": ("আপনার পেআউট সেট আপ করুন", "প্রতি সপ্তাহে আপনাকে টাকা পাঠাতে আপনার ব্যাংকের তথ্য যোগ করুন। শেষ করতে এই লিংকটি খুলুন (৭ দিন কাজ করবে): {link}"),
        "es": ("Configura tus pagos", "Agrega tus datos bancarios para que podamos pagarte cada semana. Abre este enlace para terminar (funciona 7 días): {link}"),
    },
}

# "1 item" / "3 items"
# R86: a delivery partner's document, as the review messages name it ({document}).
DOCUMENT_NAMES = {
    "licence": {"en": "driving licence", "hi": "ड्राइविंग लाइसेंस", "te": "డ్రైవింగ్ లైసెన్స్", "ta": "ஓட்டுநர் உரிமம்", "kn": "ಚಾಲನಾ ಪರವಾನಗಿ", "mr": "ड्रायव्हिंग लायसन्स", "bn": "ড্রাইভিং লাইসেন্স", "es": "licencia de conducir"},
    "insurance": {"en": "insurance", "hi": "बीमा", "te": "బీమా", "ta": "காப்பீடு", "kn": "ವಿಮೆ", "mr": "विमा", "bn": "বিমা", "es": "seguro"},
    "background_check": {"en": "background check", "hi": "बैकग्राउंड जांच", "te": "నేపథ్య తనిఖీ", "ta": "பின்னணிச் சரிபார்ப்பு", "kn": "ಹಿನ್ನೆಲೆ ಪರಿಶೀಲನೆ", "mr": "पार्श्वभूमी तपासणी", "bn": "ব্যাকগ্রাউন্ড যাচাই", "es": "verificación de antecedentes"},
}

ITEMS = {
    "en": ("{n} item", "{n} items"),
    "hi": ("{n} आइटम", "{n} आइटम"),
    "te": ("{n} ఐటమ్", "{n} ఐటమ్స్"),
    "ta": ("{n} பொருள்", "{n} பொருட்கள்"),
    "kn": ("{n} ಐಟಂ", "{n} ಐಟಂಗಳು"),
    "mr": ("{n} आयटम", "{n} आयटम"),
    "bn": ("{n}টি আইটেম", "{n}টি আইটেম"),
    "es": ("{n} artículo", "{n} artículos"),
}

EMAIL_FOOTER = {
    "en": "BhojanGo · Local restaurants, delivered fairly. These emails are about your BhojanGo orders.",
    "hi": "BhojanGo · स्थानीय रेस्टोरेंट, निष्पक्ष डिलीवरी। ये ईमेल आपके ऑर्डर के बारे में हैं।",
    "te": "BhojanGo · స్థానిక రెస్టారెంట్‌లు, న్యాయమైన డెలివరీ. ఈ ఈమెయిల్స్ మీ ఆర్డర్‌ల గురించి.",
    "ta": "BhojanGo · உள்ளூர் உணவகங்கள், நியாயமான டெலிவரி. இந்த மின்னஞ்சல்கள் உங்கள் BhojanGo ஆர்டர்கள் பற்றியவை.",
    "kn": "BhojanGo · ಸ್ಥಳೀಯ ರೆಸ್ಟೋರೆಂಟ್‌ಗಳು, ನ್ಯಾಯಯುತ ಡೆಲಿವರಿ. ಈ ಇಮೇಲ್‌ಗಳು ನಿಮ್ಮ BhojanGo ಆರ್ಡರ್‌ಗಳ ಬಗ್ಗೆ.",
    "mr": "BhojanGo · स्थानिक रेस्टॉरंट, योग्य पद्धतीने डिलिव्हरी. हे ईमेल तुमच्या BhojanGo ऑर्डरबद्दल आहेत.",
    "bn": "BhojanGo · স্থানীয় রেস্তোরাঁ, ন্যায্যভাবে ডেলিভারি। এই ইমেলগুলি আপনার BhojanGo অর্ডার নিয়ে।",
    "es": "BhojanGo · Restaurantes locales, con entregas justas. Estos correos son sobre tus pedidos de BhojanGo.",
}
# R15: who operates BhojanGo in the recipient's country (Markets setting "legal"); {name} is data.
EMAIL_OPERATOR = {
    "en": "BhojanGo is operated by {name}.",
    "hi": "BhojanGo का संचालन {name} करती है।",
    "te": "BhojanGoను {name} నిర్వహిస్తుంది.",
    "ta": "BhojanGo-ஐ {name} நடத்துகிறது.",
    "kn": "BhojanGo ಅನ್ನು {name} ನಡೆಸುತ್ತದೆ.",
    "mr": "BhojanGo चे संचालन {name} करते.",
    "bn": "BhojanGo পরিচালনা করে {name}।",
    "es": "BhojanGo es operado por {name}.",
}
EMAIL_TOTAL = {"en": "Total", "hi": "कुल", "te": "మొత్తం", "ta": "மொத்தம்", "kn": "ಒಟ್ಟು", "mr": "एकूण",
               "bn": "মোট", "es": "Total"}
EMAIL_ORDER = {"en": "Order", "hi": "ऑर्डर", "te": "ఆర్డర్", "ta": "ஆர்டர்", "kn": "ಆರ್ಡರ್", "mr": "ऑर्डर",
               "bn": "অর্ডার", "es": "Pedido"}


def entries() -> dict[str, dict[str, str]]:
    """Every text here as "<name>" → {language: text}, for the CI check (tools/i18n)."""
    out: dict[str, dict[str, str]] = {}
    for key, texts in CATALOGUE.items():
        out[f"{key}.title"] = {lang: t[0] for lang, t in texts.items()}
        out[f"{key}.body"] = {lang: t[1] for lang, t in texts.items()}
    out["arriving"] = ARRIVING
    out["items.one"] = {lang: t[0] for lang, t in ITEMS.items()}
    out["items.other"] = {lang: t[1] for lang, t in ITEMS.items()}
    out["email.footer"], out["email.total"], out["email.order"] = EMAIL_FOOTER, EMAIL_TOTAL, EMAIL_ORDER
    out["email.operator"] = EMAIL_OPERATOR
    out.update({f"document.{k}": v for k, v in DOCUMENT_NAMES.items()})
    return out


# R17: incident messages (admin's bulk message tool) live in shared.texts, so admin can preview them.
CATALOGUE.update({f"incident_{k}": v for k, v in INCIDENT_MESSAGES.items()})


@dataclass(frozen=True)
class Rendered:
    key: str
    language: str
    title: str
    body: str
    params: dict[str, str]  # the placeholder values (DLT variables)

    @property
    def sms(self) -> str:
        return f"BhojanGo: {self.body}"

    @property
    def dlt_template(self) -> str:
        return f"{self.key}_{self.language}"


def render(key: str, language: str, **params: object) -> Rendered:
    """Fill a message. ``eta`` (a formatted time) becomes the "Arriving around"
    sentence; without it the sentence is left out. A missing ``rider`` name reads
    "Your delivery partner" in the language. A quick message (``order_message``) sent as a
    ``preset`` by ``from_role`` is shown in the reader's language; free text as written."""
    language = language if language in LANGUAGES else "en"
    texts = CATALOGUE[key]
    title, body = texts.get(language, texts["en"])
    values = {k: str(v) for k, v in params.items() if v is not None and v != ""}
    if isinstance(params.get("items"), int):
        one, many = ITEMS.get(language, ITEMS["en"])
        values["items"] = (one if params["items"] == 1 else many).format(n=params["items"])
    eta = values.get("eta")
    values["arriving"] = ARRIVING.get(language, ARRIVING["en"]).format(eta=eta) if eta else ""
    if values.get("document") in DOCUMENT_NAMES:
        values["document"] = DOCUMENT_NAMES[values["document"]].get(language, DOCUMENT_NAMES[values["document"]]["en"])
    if not values.get("rider"):
        values["rider"] = fallback_name("rider", language)
    if key == "order_message":
        side = values.get("from_role", "")
        values["text"] = preset_text(side, values.get("preset"), language) or values.get("text", "")
        if not values.get("name"):
            values["name"] = fallback_name(side, language)
    used = {k: values.get(k, "") for k in _placeholders(title + body)}
    filled_title, filled_body = title.format(**used), body.format(**used)
    return Rendered(key, language, filled_title.strip(), " ".join(filled_body.split()), used)


def _placeholders(text: str) -> list[str]:
    import string

    return [f for _, f, _, _ in string.Formatter().parse(text) if f]


# ── formatting ────────────────────────────────────────────────────────────────

def money(amount: Decimal | float | str, currency: str) -> str:
    """₹1,24,050.00 (Indian grouping) or $1,240.50: the one backend formatter (shared.money)."""
    return format_money(amount, currency)


def minor_to_money(minor: int | str, currency: str) -> str:
    return money(Decimal(int(minor)) / 100, currency)


def to_customer_money(amount: Decimal | float | str, currency: str) -> str:
    """What a customer's message says about money they paid or get back. R37: exact paise (₹385.80), as
    on the bill and the receipt (R36 had whole rupees; menus and carts still show them)."""
    return format_money(amount, currency)


def minor_to_customer_money(minor: int | str, currency: str) -> str:
    return to_customer_money(Decimal(int(minor)) / 100, currency)


def clock(at: datetime | str | None, timezone: str) -> str | None:
    """8:24 PM in the city's time."""
    if not at:
        return None
    when = datetime.fromisoformat(at) if isinstance(at, str) else at
    local = when.astimezone(ZoneInfo(timezone))
    hour = local.hour % 12 or 12
    return f"{hour}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def order_code(order_id: str) -> str:
    return "#" + order_id.replace("-", "")[:6].upper()


def period(start: date, end_exclusive: date) -> str:
    """3–9 Nov (the run's end date is exclusive)."""
    from datetime import timedelta

    last = end_exclusive - timedelta(days=1)
    if start.month == last.month:
        return f"{start.day}–{last.day} {last.strftime('%b')}"
    return f"{start.day} {start.strftime('%b')} – {last.day} {last.strftime('%b')}"


def operator_line(language: str, operator: dict | None) -> str:
    """ "BhojanGo is operated by <legal name>, <address>." from Markets, or "" when the country has none set."""
    op = operator or {}
    if not op.get("name"):
        return ""
    name = op["name"] + (f", {op['address']}" if op.get("address") else "")
    return EMAIL_OPERATOR.get(language, EMAIL_OPERATOR["en"]).format(name=name)


def email_html(r: Rendered, *, total: str | None = None, code: str | None = None, operator: dict | None = None) -> str:
    """The brand email: Peacock heading, the message, an optional total line. Colours, sizes and radius from the design tokens."""
    esc = html.escape
    c, sz, sp = T.COLOR, T.EMAIL["size"], T.EMAIL["space"]
    rows = ""
    if total:
        rows = (f'<tr><td style="padding:{sp["md"]}px 0 0;color:{c["muted"]}">{esc(EMAIL_ORDER[r.language])} {esc(code or "")}</td>'
                f'<td style="padding:{sp["md"]}px 0 0;text-align:right;font-weight:700">{esc(EMAIL_TOTAL[r.language])} {esc(total)}</td></tr>')
    op = operator_line(r.language, operator)
    op_row = f'<tr><td colspan="2" style="font-size:{sz["caption"]}px;color:{c["muted"]};padding-top:{sp["sm"]}px">{esc(op)}</td></tr>' if op else ""
    return f"""<!doctype html><html lang="{r.language}"><body style="margin:0;background:{c["porcelain"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{c["porcelain"]};padding:{T.EMAIL["padding"]}px {T.EMAIL["gutter"]}px">
<tr><td align="center"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="max-width:{T.EMAIL["width"]}px;background:{c["white"]};border-radius:{T.EMAIL["radius"]}px;padding:{T.EMAIL["padding"]}px;font-family:Inter,
 'Noto Sans Devanagari','Noto Sans Telugu','Noto Sans Tamil','Noto Sans Kannada','Noto Sans Bengali',Arial,sans-serif;color:{c["kohl"]}">
<tr><td colspan="2" style="font-size:{sz["brand"]}px;font-weight:700;color:{c["peacock"]};padding-bottom:{sp["lg"]}px">BhojanGo</td></tr>
<tr><td colspan="2" style="font-size:{sz["title"]}px;font-weight:700;padding-bottom:{sp["sm"]}px">{esc(r.title)}</td></tr>
<tr><td colspan="2" style="font-size:{sz["body"]}px;line-height:{T.EMAIL["lineHeight"]}">{esc(r.body)}</td></tr>
{rows}
<tr><td colspan="2" style="font-size:{sz["small"]}px;color:{c["muted"]};padding-top:{sp["xl"]}px">{esc(EMAIL_FOOTER[r.language])}</td></tr>
{op_row}
</table></td></tr></table></body></html>"""
