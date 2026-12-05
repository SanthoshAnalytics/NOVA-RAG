"""Decide what kind of message the user sent, before any document search happens.

Small talk (greetings, thanks, goodbyes, "how are you", who/what is NOVA, date/time, simple arithmetic) is answered
locally by fixed rules: no documents, no embedding model and no API key are needed. Only whole-message matches
count, so "hello, what is the refund policy?" is still a document question.
"""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Intent:
    kind: str                # greeting | smalltalk | math | question
    reply: str | None = None


def _norm(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s'+\-*/().%^=]", " ", t)
    t = re.sub(r"\b(please|pls|nova|there|again|buddy|friend|nanba|nanbaa|nanbare|anna|akka|thambi|machan|machi|bro|sir|madam|da)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip(" .'")


_GREET = re.compile(r"^(hi+|hello+|hey+|hiya|howdy|yo|heya|greetings|hola|namaste|vanakkam|vanakam|vannakam|vanakkamm|good (morning|afternoon|evening|day)|"
                    r"morning|evening|afternoon|sup|what'?s up|whats up|wassup)( (everyone|all|guys|team))?$")
_HOW = re.compile(r"^((hi+|hello+|hey+) )?(how are you|how are you doing|how are you today|how r u|how'?s it going|"
                  r"hows it going|how do you do|how have you been|how'?s your day|are you ok|you good|how you doing)( today)?$")
_TAMIL_HOW = re.compile(r"^((vanakkam|vanakam) )?(epd?i|eppadi) (irukk?(ing|eng)(a|ala)|irukkeenga|irukinga|irukeenga|irukka|irukkinga)( ?(nalla|ok))?$|^nalla irukkingala$")
_TAMIL_THANKS = re.compile(r"^(nandri|romba nandri|mikka nandri|nanri|romba nanri)$")
_TAMIL_BYE = re.compile(r"^(poitu varen|poitu varaen|poitu vaaren|sari bye|sari poitu varen|poyittu varen)$")
_THANKS = re.compile(r"^(thanks|thank you|thank u|thx|ty|cheers|thanks a lot|thank you so much|thanks so much|"
                     r"many thanks|much appreciated|appreciate it|thanks a bunch|great thanks|ok thanks|okay thanks)$")
_BYE = re.compile(r"^(bye|bye bye|goodbye|good bye|see you|see ya|see you later|see you soon|later|cya|take care|"
                  r"good night|goodnight|gn|talk later|ttyl|have a good one)$")
_ACK = re.compile(r"^(ok|okay|k|cool|great|nice|awesome|got it|alright|sure|perfect|sounds good|good|fine|"
                  r"understood|i see|makes sense|wow)$")
_SORRY = re.compile(r"^(sorry|my bad|oops|apologies)$")
_IDENT = re.compile(r"^(who are you|what are you|what is your name|what'?s your name|whats your name|who is this|"
                    r"tell me about yourself|introduce yourself|are you a bot|are you ai|are you a robot)$")
_HELP = re.compile(r"^(help|help me|what can you do|what do you do|how do you work|how does this work|how to use this|"
                   r"how can you help( me)?|what can i ask( you)?)$")
_TIME = re.compile(r"^(what('?s| is) the time|what time is it|what('?s| is) the time now|current time|time now|tell me the time)$")
_DATE = re.compile(r"^(what('?s| is) (the )?(today'?s )?date( today)?|what day is (it|today)|today'?s date|"
                   r"what('?s| is) today|which day is (it|today)|current date)$")
_MATH = re.compile(r"^(what('?s| is) |calculate |compute |solve )?([-+*/().%^\d\s]|x(?=\s*\d))+\??$")

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e6):
            raise ValueError("too large")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported")


def safe_math(expression: str) -> str | None:
    """Evaluate plain arithmetic with an AST whitelist (never eval). None if it is not simple arithmetic."""
    expr = expression.replace("^", "**").replace("x", "*").replace("%", "%")
    if not re.search(r"\d", expr) or not re.search(r"[-+*/%]", expr.lstrip("-+")):
        return None
    try:
        value = _eval(ast.parse(expr.strip(), mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return None
    if isinstance(value, float):
        value = round(value, 10)
        if value == int(value) and abs(value) < 1e15:
            value = int(value)
    return f"{value:,}" if isinstance(value, int) and abs(value) >= 10000 else str(value)


def _part_of_day(now: datetime) -> str:
    return "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"


def classify(question: str, *, docs_ready: int = 0, now: datetime | None = None) -> Intent:
    """Return a ready-made reply for small talk, or Intent("question") when the message needs real work."""
    now = now or datetime.now()
    raw = question.strip()
    t = _norm(raw)
    if not t or len(t) > 60:
        return Intent("question")

    hint = ("Ask me anything about your documents, or just chat."
            if docs_ready else "Upload a document in **My Documents** and ask me about it, or just chat.")

    if _TAMIL_HOW.match(t):
        return Intent("smalltalk", "Nalla irukken, nandri! 😊 Neenga eppadi irukkinga? " + hint)
    if _TAMIL_THANKS.match(t):
        return Intent("smalltalk", "Mikka nandri! 🙏 Vera edhavadhu venumna kelunga.")
    if _TAMIL_BYE.match(t):
        return Intent("smalltalk", "Sari, poitu vaanga! 👋 Meendum sandhippom.")
    if re.match(r"^(vanakkam|vanakam|vannakam|vanakkamm)( (everyone|all|guys|team))?$", t):
        return Intent("greeting", f"Vanakkam! 🙏 I'm NOVA, your personal knowledge assistant. {hint}")
    if _HOW.match(t):
        return Intent("smalltalk", "I'm doing great, thanks for asking! 😊 How can I help you today? " + hint)
    if _GREET.match(t):
        m = re.match(r"^good (morning|afternoon|evening)", t)
        opener = f"Good {m.group(1)}!" if m else "Hello!"
        return Intent("greeting", f"{opener} 👋 I'm NOVA, your personal knowledge assistant. {hint}")
    if _THANKS.match(t):
        return Intent("smalltalk", "You're welcome! Let me know if there's anything else you'd like to find out.")
    if _BYE.match(t):
        night = t in ("good night", "goodnight", "gn")
        return Intent("smalltalk", ("Good night! Sleep well. 🌙" if night else "Goodbye! 👋 Come back any time.")
                      + " Your documents and chats will be here.")
    if _SORRY.match(t):
        return Intent("smalltalk", "No problem at all! What would you like to do next?")
    if _ACK.match(t):
        return Intent("smalltalk", "Glad to hear it! Anything else I can help with?")
    if _IDENT.match(t):
        return Intent("smalltalk", "I'm **NOVA**, your personal knowledge studio. You upload PDF, Word, TXT or Markdown "
                      "files and I answer questions using only what is in them, with citations so you can check every "
                      "answer. I can also chat and help with simple everyday questions.")
    if _HELP.match(t):
        return Intent("smalltalk", "Here's what I can do:\n\n- **Answer questions from your documents** with citations "
                      "(upload files in *My Documents*).\n- **Say clearly when something isn't in your files**, instead "
                      "of guessing.\n- **Chat**: greetings, thanks, the date and time, quick maths"
                      + (", and general questions once an AI model is connected." ) + "\n\n" + hint)
    if _TIME.match(t):
        return Intent("smalltalk", f"It's {now.strftime('%I:%M %p').lstrip('0')} on this computer.")
    if _DATE.match(t):
        return Intent("smalltalk", f"Today is {now.strftime('%A, %d %B %Y')}.")
    mm = _MATH.match(t)
    if mm:
        body = re.sub(r"^(what('?s| is) |calculate |compute |solve )", "", t).strip(" ?=")
        result = safe_math(body)
        if result is not None:
            return Intent("math", f"{body} = **{result}**")
    return Intent("question")


# Words that say the user means their uploaded files, so a miss must be reported as "not in your documents".
_DOC_CUE = re.compile(
    r"\b(document|documents|doc|docs|file|files|pdf|upload(ed)?|my notes|the notes|handbook|manual|report|paper|"
    r"article|chapter|page \d+|section|according to|in the text|the text|the policy|summari[sz]e|summary|"
    r"this (book|text|article|paper|file)|mentioned|states?|say|says)\b", re.IGNORECASE)


def mentions_documents(question: str) -> bool:
    return bool(_DOC_CUE.search(question))
