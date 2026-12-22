"""Finite command grammar shared by the planner and the desktop capability registry."""
import re

PANELS = {
    "world": "world|world view|cortex|cognitive|intelligence centre|कॉर्टेक्स|कॉर्टेक्स सेंटर",
    "activity": "activity|activity timeline|timeline",
    "diagnostics": "diagnostics?|system diagnostics|डायग्नोस्टिक्स",
    "privacy": "privacy|privacy settings", "goals": "goals?|objectives",
    "memory": "memories|memory(?: centre)?|मेमोरी",
    "api": r"(?:current )?(?:api|a p i|एपीआई)(?: usage| budget| dashboard| stats| उपयोग)?",
    "settings": "settings|preferences panel|सेटिंग्स",
    "study": "study plan(?:ner)?|study dashboard|jee|study progress",
    "brief": "(?:daily|morning)(?: intelligence)? briefing", "evening": "evening (?:briefing|summary)",
    "expanded": "aurora|aurora panel|ऑरोरा", "compact": "compact|compact orb|orb",
    "stark": "stark|full ?screen|स्टार्क", "palette":"command palette|palette",
    "tray":r"minimi[sz]e(?: the)?(?: assistant| jarvis| cortex)?|return to desktop|hide jarvis|show desktop",
}
def clean(text):
    s=" ".join(text.lower().strip(" .?!।").replace("’","'").split())
    s=re.sub(r"^(?:(?:hey |ok )?(?:jarvis|जार्विस)[ ,]+|please )+","",s)
    return s.replace("corepeks","cortex").replace("core tex","cortex").replace("center","centre")

def interface(text):
    s=clean(text)
    if s=="return to desktop":return "tray"
    s=re.sub(r"^(?:cortex[, ]+(?=open |show |display |switch ))?(?:(?:open|show(?: me)?|display|go to|bring up|return to|activate|switch to|enter|enable|खोलो) )?(?:the |my |mera |मेरी )?","",s)
    s=re.sub(r" (?:please|kholo|dikhao|open karo|dikha do|chalu karo|खोलो|दिखाओ|चालू करो|on(?: karo)?)$","",s)
    s=re.sub(r" (?:mode|panel|tab|मोड)$","",s)
    s=re.sub(r"^(?:cortex|cognitive)(?: centre| dashboard| hub)?(?: +|$)","",s) or ("world" if s.startswith(("cortex","cognitive")) else "")
    return next((k for k,v in PANELS.items() if re.fullmatch(v,s)),None)

def reflex(text):
    s=clean(text)
    for name,pattern in (
        ("time",r"time|what(?:'s| is) the time|what time is it|kitne baje (?:hain|hai)|कितने बजे हैं"),
        ("battery",r"(?:what(?:'s| is) |show )?(?:my |the )?(?:laptop )?battery(?: percentage| status| level| kitni hai)?|बैटरी कितनी है"),
        ("health",r"(?:show |check )?(?:my )?(?:system|jarvis|cortex) (?:status|health)"),
        ("identity",r"who are you|what(?:'s| is) your version|what version are you(?: running)?|what are your (?:modes|tabs|tools)"),
        ("notepad","open notepad|notepad kholo|नोटपैड खोलो"),
        ("apple","open apple music|apple music kholo|एप्पल म्यूजिक खोलो"),
        ("pause","pause (?:apple )?music|music pause karo|संगीत रोको"),
        ("resume","(?:play|resume) (?:apple )?music|music chalao|संगीत चलाओ"),
    ):
        if re.fullmatch(pattern,s):return name
    return None

