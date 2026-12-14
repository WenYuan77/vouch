"""The film's words and its cut. Times are seconds relative to marks in the take."""

NARRATION = {
    "intro": "This is Vouch. A shopping assistant that shows its receipts.",
    "browse": "You're on a store, looking at a shirt, and you have a question.",
    "click": "Click the Vouch icon.",
    "build": "The first time anyone opens a store, Vouch reads its public catalog. Here, that took seventeen seconds.",
    "ready": "It already knows which product you're looking at.",
    "ask": "So ask what you would ask in the shop.",
    "answer": "The answer is written from the store's own catalog and policies.",
    "receipt": "And it comes with a receipt. Every fact in the answer was checked against the store's data before you saw it. Each one shows where it came from.",
    "other": "It works on other Shopify stores too. Nothing is installed on the store's side.",
    "again": "On a different site, Vouch sees nothing until you click again.",
    "harder": "Now, a harder question.",
    "caught": "This time, the first draft claimed more than the catalog says. The checker caught it, and the claim was removed before the answer was sent.",
    "outro": "Vouch, for Chrome. It never reads the page. Only the store's public catalog.",
}

# How the narration is spoken. gpt-4o-mini-tts takes this as a separate instruction.
VOICE = "nova"
DELIVERY = (
    "A calm, warm product-demo narrator. Natural, unhurried pace with clear diction. "
    "Understated and confident, like explaining something useful to a friend. No hype, no sing-song."
)

# (name, from, to, narration or None, options). from/to are (mark, offset).
# speed: playback rate of the footage. A scene lasts at least as long as its narration.
SCENES = [
    ("browse", ("store", 0.2), ("click", -1.3), "browse", {"speed": 1.25}),
    ("click", ("click", -1.3), ("click", 1.0), "click", {}),
    ("build", ("click", 1.0), ("ready", -0.3), "build", {"fit": True}),
    ("ready", ("ready", -0.3), ("q1_type", 0.0), "ready", {}),
    ("ask", ("q1_type", 0.0), ("q1_sent", 0.3), "ask", {}),
    ("wait", ("q1_sent", 0.3), ("q1_done", 0.0), None, {"speed": 2.2}),
    ("answer", ("q1_done", 0.0), ("receipt", -1.2), "answer", {}),
    ("receipt", ("receipt", -1.2), ("receipt_closed", -0.9), "receipt", {}),
    ("other", ("leave", 0.2), ("click2", -1.3), "other", {"fade": True}),
    ("again", ("click2", -1.3), ("q3_1_type", 0.0), "again", {}),
    ("harder", ("q3_1_type", 0.0), ("q3_1_sent", 0.3), "harder", {}),
    ("wait2", ("q3_1_sent", 0.3), ("q3_1_done", 0.0), None, {"speed": 3.0}),
    ("caught", ("q3_1_done", 0.0), ("receipt2", -1.2), "caught", {"spill": True}),
    ("receipt2", ("receipt2", -1.2), ("end", 0.0), None, {}),
]
INTRO_SECONDS = 4.6
OUTRO_SECONDS = 6.4


# The music under the film (music.py). How far below the voice it sits while
# somebody is speaking, and how far it comes up in the pauses, in decibels.
MUSIC = True
MUSIC_UNDER_VOICE_DB = 18.0
MUSIC_LIFT_DB = 9.0
