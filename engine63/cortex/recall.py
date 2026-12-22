"""Local, evidence-bound personal recall. Never infer preferences from durations."""
import re, unicodedata

ALIASES={
 "favorite":"favourite|fav|favou?rite|preferred|preference|prefer|pasandida|pasandeeda|pasandidaa|pasand|पसंदीदा|पसन्दीदा|पसंद|फेवरेट|पसन्द|favourite",
 "subject":"subjects?|vishay|विषय|सब्जेक्ट|सब्जैक्ट",
 "jee":"जेईई|जे ई ई|जी ई ई|j e e",
 "physics":"भौतिक विज्ञान|भौतिकी|फिजिक्स|फ़िज़िक्स|भौतिक|phy",
 "chemistry":"रसायन विज्ञान|रसायन|केमिस्ट्री|chem",
 "mathematics":"गणित|मैथ्स|मैथ|maths?",
 "study":"studies|studied|studying|padha|padhi|padhai|पढ़ा|पढ़ी|preparation|prep|padhai|पढ़ाई|तैयारी|taiyari|tyari",
 "my":"mera|meri|mere|mujhe|मेरा|मेरी|मेरे|मुझे",
 "goal":"goals|target|aim|लक्ष्य|lakshya",
 "name":"नाम|naam", "color":"colour|रंग|rang"
}
PATTERNS=[(key,re.compile(r"(?<!\S)(?:"+unicodedata.normalize("NFC",val)+r")(?!\S)")) for key,val in ALIASES.items()]
SCIENCE={"physics","chemistry","mathematics"}

def norm(text):
    s=" ".join(re.sub(r"[,?.!।:;/_–-]+"," ",unicodedata.normalize("NFC",text.casefold().replace("’","'"))).split())
    for key,pattern in PATTERNS:s=pattern.sub(key,s)
    return s

def kind(text):
    s=re.sub(r"^(?:hey )?(?:jarvis|जार्विस) ","",norm(text))
    if re.match(r"^(?:remember|forget|save|update|change|correct|delete|record|log|start|set|yaad|please remember)\b",s):return ""
    if re.search(r"\b(?:and then|and (?:open|start|explain|compare))\b",s):return ""
    t=set(s.split())
    if "subject" in t and ("study" in t or "time" in t or "समय" in t) and re.search(r"\bmost\b|sabse (?:zyada|jyada)|सबसे (?:ज्यादा|अधिक|ज़्यादा)",s) and "favorite" not in t:
        return "study_minutes"
    personal="my" in t or bool(re.search(r"\bi (?:favorite|like|love|tell|say|choose)\b",s))
    question=bool(re.search(r"^(?:what|which|who|where|tell me|remind me|do i|is my|can you tell|could you tell|what's)\b|\b(?:kya|kaun|konsa|kaunsa|kon|what|which)\b|क्या|कौन|बताओ|batao",s))
    if not personal or not question:return ""
    if s.startswith(("what was the last application","what was i doing","what do you remember","what are your","what is my battery","what's my battery")):return ""
    if t&{"brother","friend","sister","teacher","chapter","topic","book","should","recommend"}:return ""
    if "subject" in t and ("favorite" in t or re.search(r"i (?:like|love)",s)):return "subject_preference"
    if "favorite" in t and t&SCIENCE and "jee" in t:return "subject_preference"
    if re.search(r"^(?:what(?:'s| is| are| was)|who is|tell me|remind me of) my ",s) or t&{"favorite","goal","name"} or "did i tell you about" in s:
        if t&{"progress","battery","time","status","usage","scores","score","mistakes","mock","timer","schedule_today","weather","calendar","next","today","tasks","version","current","accuracy","deadline","playing"}:return ""
        if t&{"goal","color","favorite","name","birthday","age","city","school","hometown","location","language","address","class","nickname","hobby","schedule","college","exam"} or "did i tell you about" in s:
            return "personal_fact"
    return ""

def subject_value(text):
    s=norm(text)
    t=set(s.split())
    values=t&SCIENCE
    if "subject" not in t or "favorite" not in t or len(values)!=1:return None
    if t&{"not","never","don't","nahi","नहीं","was","formerly","previously","least","brother","sister","friend","teacher","chapter","book","topic"}:return None
    if re.search(r"\b(?:favorite (?:study |jee )*subject|subject (?:i |is my )?favorite|subject .*favorite|subject i like)\b",s) or "favorite" in t and "my" in t and "subject" in t:
        return next(iter(values))
    return None

def scope(text):
    s=norm(text)
    return next((key for key in ("jee","neet","school","college","boards") if key in s.split()),"general")

def answer(db,text,intent,goals=None):
    evidence=dict(answer_verified=False,factual_correctness="unknown",sources=[])
    def found(msg,sources):
        evidence.update(answer_verified=True,factual_correctness="supported_by_records",sources=sources)
        return msg,evidence
    if intent=="study_minutes":
        from ..tools import study
        data=study.snapshot()["by_subject"]
        scores={k:int(v.get("minutes_total",0)) for k,v in data.items() if k in ("Physics","Chemistry","Mathematics")}
        best=max(scores.values(),default=0)
        if best<=0:return "I have no recorded study minutes by subject.",evidence
        names=", ".join(k for k,v in scores.items() if v==best)
        return found(f"Most recorded study time: {names}, {best} minutes.",[dict(source="study.sessions",minutes=best)])
    if not db.enabled:return "Memory is disabled. I cannot confirm that from saved records.",evidence
    words=set(norm(text).split())
    def cite(r):return {k:r[k] for k in ("id","source","confidence","provenance")}
    if intent=="subject_preference":
        rows=[(r,subject_value(r["fact_text"])) for r in db.query_semantic("subject favorite",limit=400) if r["provenance"]=="explicit_user" and r["confidence"]>=.8]
        rows=[(r,v) for r,v in rows if v and (scope(r["fact_text"]) in {scope(text),"general"} or scope(text)=="general")]
        exact=[x for x in rows if scope(x[0]["fact_text"])==scope(text)]
        pool=exact or rows
        values={v for _,v in pool}
        if len(values)>1:
            evidence.update(factual_correctness="conflicting_records",sources=[cite(r) for r,_ in pool])
            return "Your saved subject preferences conflict. Which subject should I use?",evidence
        if not values:return "I don't have a confirmed favourite subject saved.",evidence
        value=next(iter(values))
        label=value.title()
        prefix="For JEE, " if scope(pool[0][0]["fact_text"])=="jee" else ""
        msg=(prefix+"your" if prefix else "Your")+" saved favourite subject is "+label+"."
        if re.search("[\u0900-\u097f]",text):msg="आपका पसंदीदा विषय "+label+" है।"
        elif re.search(r"\b(?:mera|kaunsa|kya|mujhe|pasand)\b",text,re.I):msg="Aapka favourite subject "+label+" hai."
        if words&SCIENCE and value not in words:msg="Your saved preference is "+label+"."
        evidence["subject"]=value
        return found(msg,[cite(r) for r,v in pool if v==value])
    terms=words-set("i do did my is about the was you say tell to what what's who which where me for a are can please remind of jarvis hey mera kya hai ka sa kaun".split())
    if not terms:return "Which saved fact do you mean?",evidence
    matches=[]
    for r in db.query_semantic(" ".join(sorted(terms)),limit=100):
        body=set(norm(r["fact_text"]).split())
        if r["provenance"]=="explicit_user" and r["confidence"]>=.8 and terms<=body:matches.append(r)
    if matches:return found("You told me: "+"; ".join(r["fact_text"] for r in matches[:3]),[cite(r) for r in matches[:3]])
    if goals and "goal" in terms:
        saved=[g for g in goals.list_goals("active",limit=20) if terms-{"goal"}<=set(norm(g["title"]).split())]
        if saved:return found("Saved goals: "+"; ".join(g["title"] for g in saved[:3]),[dict(source="goals",id=g["id"]) for g in saved[:3]])
    return "I couldn't find a matching saved fact.",evidence

