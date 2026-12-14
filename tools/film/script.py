"""The film's words and its cut. Times are seconds relative to marks in the take."""

# What is said, per language. *Stars* mark the words a caption sets apart; the
# voice never sees them.
LINES = {
    "en": {
        "intro": "This is Vouch. A shopping assistant that shows its receipts.",
        "browse": "You're on a store, looking at a shirt, and you have *a question*.",
        "click": "Click the *Vouch icon*.",
        "build": "The first time anyone opens a store, Vouch reads its *public catalog*. Here, that took *seventeen seconds*.",
        "ready": "It already knows *which product* you're looking at.",
        "ask": "So ask what you would ask *in the shop*.",
        "answer": "The answer is written from the store's *own catalog and policies*.",
        "receipt": "And it comes with *a receipt*. Every fact in the answer was *checked* against the store's data before you saw it. Each one shows *where it came from*.",
        "other": "It works on *other Shopify stores* too. *Nothing is installed* on the store's side.",
        "again": "On a different site, Vouch sees *nothing* until you click again.",
        "harder": "Now, a *harder question*.",
        "caught": "This time, the first draft claimed *more than the catalog says*. The checker caught it, and the claim was *removed* before the answer was sent.",
        "outro": "Vouch, for Chrome. It never reads the page. Only the store's public catalog.",
    },
    "zh": {
        "intro": "这是 Vouch。一个有凭有据的 AI 导购。",
        "browse": "你在逛一家店，看中了一件衬衫，想*问个问题*。",
        "click": "点一下 *Vouch 图标*。",
        "build": "一家店第一次被打开时，Vouch 会读取它*公开的商品目录*。这一次，用了*十七秒*。",
        "ready": "它已经知道你正在看*哪件商品*。",
        "ask": "接下来，像*在店里问店员*那样问就行。",
        "answer": "回答的内容，来自这家店*自己的商品目录和政策*。",
        "receipt": "而且附带*一张小票*。回答里的每一条事实，在你看到之前，都和店铺的数据*核对过*。每一条都标明了*出处*。",
        "other": "换一家 *Shopify 店铺*，它同样能用。店铺那边*什么都不用装*。",
        "again": "到了另一个网站，Vouch *什么也看不到*，直到你再点一次。",
        "harder": "现在，问个*难一点的*。",
        "caught": "这一次，初稿说的*比商品目录能证明的更多*。核对环节发现了，这条说法在回答发出之前就被*删掉了*。",
        "outro": "Vouch，Chrome 插件。它从不读取网页，只读店铺公开的商品目录。",
    },
}


def spoken(lang: str) -> dict[str, str]:
    """The lines as the voice reads them."""
    return {name: text.replace("*", "") for name, text in LINES[lang].items()}


# How the narration is spoken. gpt-4o-mini-tts takes this as a separate instruction.
VOICE = "nova"
DELIVERY = {
    "en": (
        "A calm, warm product-demo narrator. Natural, unhurried pace with clear diction. "
        "Understated and confident, like explaining something useful to a friend. No hype, no sing-song."
    ),
    "zh": (
        "用标准普通话解说，像在向朋友介绍一个好用的工具：平静、温暖、自信，语速自然从容，吐字清晰。"
        "不要夸张，不要播音腔，也不要广告腔。Vouch、Chrome、Shopify 这几个词按英文原样读。"
    ),
}

# The words on the two cards, and the note under the last one.
CARDS = {
    "en": {
        "tagline": "A shopping assistant that<br><em>shows its receipts</em>.",
        "kicker": "A Chrome extension for Shopify stores",
        "name": 'Vouch <span class="soft">for Chrome</span>',
        "points": ["Never reads the page", "Learns the site only when you click", "Free, no account"],
        "note": "An independent project, not affiliated with the stores shown. Answers on screen are real and unedited; waiting is sped up where marked. The browser frame is drawn; the narration is an AI voice.",
    },
    "zh": {
        "tagline": "每句话都<em>有凭有据</em><br>的 AI 导购。",
        "kicker": "逛 Shopify 店铺用的 Chrome 插件",
        "name": 'Vouch <span class="soft">Chrome 插件</span>',
        "points": ["从不读取网页", "只在你点击时才知道你在哪个网站", "免费，无需注册"],
        "note": "独立项目，与画面中出现的店铺均无关联。画面里的回答都是真实结果，未经修改；等待的部分做了加速，并有标注。浏览器外框为绘制，解说为 AI 语音。",
    },
}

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
