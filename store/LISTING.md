# Chrome 应用商店上架材料

这份文件是上架时照着填的清单。网站地址是 `https://getvouch.fly.dev`。

## 上架前要有的三样东西

1. **网站已经公开上线。** 插件要连它，商店也要求填一个能打开的隐私政策网址（`https://getvouch.fly.dev/privacy`）。
2. **用这个地址打出来的 zip。** 在项目根目录运行 `tools/package-extension.sh https://getvouch.fly.dev`，得到 `dist/vouch-extension-0.1.0.zip`。
3. **Chrome 应用商店开发者账号。** 用你自己的 Google 账号在 chrome.google.com/webstore/devconsole 注册，一次性付 5 美元。这一步只能你本人做。

## 上传步骤

1. 进入开发者后台，点 **New item**，上传 zip。
2. 按下面几节，依次填 **Store listing**、**Privacy practices**、**Distribution** 三个页面。
3. 点 **Submit for review**。审核时间不固定，新扩展通常在几天内有结果。
4. 通过后把商店链接填到 `fly.toml` 的 `VOUCH_CHROME_STORE_URL`，重新部署，网站上的按钮就会变成“添加到 Chrome”。

## Store listing

名称和一句话简介来自 zip 里的清单文件，不用在后台填：

| | English | 中文（简体） |
|---|---|---|
| 名称 | Vouch: a shopping assistant that shows its receipts | Vouch：有凭有据的 AI 导购 |
| 简介 | Ask about the Shopify store you're on. Every price, size and policy in the answer is checked against the store's catalog first. | 在你正在逛的 Shopify 店铺里直接提问。回答里的每个价格、尺码和政策，都会先和店铺的商品目录核对。 |

**Category**：Shopping

**Language**：English（再添加一个 Chinese (Simplified) 的本地化版本，用下面的中文描述）

### Description（English）

```
Vouch is a shopping assistant for Shopify stores that shows where every answer came from.

Open a store, click the Vouch icon, and ask what you would ask a good shop assistant:
• Is this in stock in my size?
• Which of these is warmer?
• Can I return it if it doesn't fit?
• What's the cheapest one that is waterproof?

HOW IT IS DIFFERENT
AI assistants can state a wrong price or invent a returns policy without noticing. Vouch does not send an answer until a second pass has checked every fact in it against the store's own catalog and policy pages. Each answer comes with a receipt: the facts it stated, and the product or policy page each one came from. If a claim cannot be supported, it is removed before you see the answer, and the receipt says so.

HOW IT WORKS
• Click the icon on a store. A panel opens beside the page.
• The first time anyone asks about a store, Vouch reads the catalog and the returns and shipping pages that the store already shows every visitor. This usually takes under a minute.
• Ask. Vouch already knows which product you have open.

PRIVACY
• Two permissions: side panel and active tab. Neither can read a page.
• Vouch learns which site you are on only at the moment you click its icon, and only for that tab.
• It cannot see page content, your cart, your account, your other tabs or your history.
• No account, no ads, no trackers. Conversation text is erased after 30 days.

GOOD TO KNOW
• Works on stores built with Shopify that publish their catalog. Most do; some do not.
• Large catalogs are read up to the first 500 products.
• Answers are checked, not guaranteed. Prices can change after the catalog was read; the store's own page is always the final word.
• English and Chinese.

Vouch is an independent project. It is not affiliated with or endorsed by Shopify or by the stores it can read.
```

### Description（中文）

```
Vouch 是一个给 Shopify 店铺用的 AI 导购，它会告诉你每句回答的依据在哪里。

打开一家店铺，点击 Vouch 图标，像问一位靠谱的店员那样提问：
• 这件有我的尺码吗？
• 这两款哪个更保暖？
• 不合适可以退吗？
• 防水的里面最便宜的是哪个？

它有什么不一样
AI 助手可能会说错价格，或者编出一条退货政策，而自己毫无察觉。Vouch 在发出回答之前，会让第二道工序把回答里的每一条事实，和店铺自己的商品目录、政策页面逐条核对。每条回答都附一张“小票”：它说了哪些事实，每一条出自哪个商品或政策页面。找不到依据的说法，会在你看到之前被删掉，小票上会写明。

怎么用
• 在店铺页面点击图标，页面旁边会打开一个面板。
• 一家店第一次被问到时，Vouch 会读取这家店本来就对所有访客公开的商品目录、退货和配送页面，通常不到一分钟。
• 开口问。Vouch 已经知道你正在看哪件商品。

隐私
• 只有两项权限：侧边栏和当前标签页。这两项都不能读取网页内容。
• 只有在你点击图标的那一刻，Vouch 才知道你在哪个网站，而且只限这一个标签页。
• 它看不到网页内容、购物车、账户、其他标签页和浏览历史。
• 没有账户，没有广告，没有追踪。对话文字在 30 天后清除。

需要知道的
• 适用于使用 Shopify 搭建并公开商品目录的店铺。大多数店铺公开，少数不公开。
• 大型店铺只读取前 500 个商品。
• 回答经过核对，但不是保证。目录读取之后价格可能变动，一切以店铺页面为准。
• 支持英文和中文。

Vouch 是独立项目，与 Shopify 及它能读取的店铺均无关联，也未获得它们的认可。
```

### 图片

都在这个文件夹里，尺寸已经符合商店要求，没有透明通道。

| 后台里的位置 | 文件 |
|---|---|
| Store icon（128×128） | zip 里自带，不用另传 |
| Screenshots（1280×800，按这个顺序） | `screenshot-1-answer.png`、`screenshot-2-receipt.png`、`screenshot-3-corrected.png`、`screenshot-4-on-this-page.png`、`screenshot-5-privacy.png` |
| Small promo tile（440×280） | `promo-small-440x280.png` |
| Marquee promo tile（1400×560，可选） | `promo-marquee-1400x560.png` |
| Promo video（可选） | 需要 YouTube 链接。把 `frontend/public/media/vouch-demo.mp4` 传到你自己的 YouTube 账号后填这里 |

截图里出现的是真实店铺（Taylor Stitch、Death Wish Coffee）的页面，每张底部都有“与店铺无关联”的说明。如果你不想在商店页面上出现别人的品牌，告诉我换成哪家店，重新出图即可（`tools/store/render.py`）。

### 其他字段

| 字段 | 填写 |
|---|---|
| Official URL | 不填（需要先在 Google Search Console 验证域名） |
| Homepage URL | `https://getvouch.fly.dev` |
| Support URL | `https://github.com/WenYuan77/vouch/issues` |
| Mature content | No |

## Privacy practices

**Single purpose**

```
Vouch answers a shopper's questions about the Shopify store open in the current tab. It opens a side panel where the shopper asks about products, sizes, stock and policies, and each answer is checked against the store's public catalog and policy pages.
```

**Permission justification**

`sidePanel`

```
Vouch's whole interface is a chat shown in Chrome's side panel, beside the store page the user is asking about. The panel is opened only when the user clicks the extension's toolbar icon.
```

`activeTab`

```
When the user clicks the toolbar icon, Vouch needs the address of that one tab to know which store the question is about, and which product page is open. activeTab gives exactly that, only after the click and only for that tab. Vouch does not inject scripts or read page content, and it requests no host permissions.
```

**Are you using remote code?** 选 **No**。所有脚本都打包在 zip 里。

**Data usage**（勾选这两项，其余不勾）

| 选项 | 是否勾选 | 原因 |
|---|---|---|
| Web history | 勾选 | 点击图标时，会把当前网站的域名、以及商品页网址中的商品标识发给服务器。只在点击之后、只针对这一个标签页，但按商店的定义它属于“访问过的网页”。 |
| Personal communications | 勾选 | 用户在面板里输入的问题会发给服务器和模型提供方。商店的分类里没有更贴切的一项，从严填写。 |
| Personally identifiable information | 不勾 | 不收集姓名、邮箱、账户。 |
| Health / Financial / Authentication | 不勾 | 不涉及。 |
| Location | 不勾 | 不收集位置。服务器只保存 IP 地址的一段加盐哈希用于限流，不保存地址本身。 |
| User activity | 不勾 | 不记录点击、滚动、按键。 |
| Website content | 不勾 | 插件读不到网页内容。 |

这两项是我从严的判断：宁可多报，少报可能导致审核被拒。

**三项声明**全部勾选，都属实：

- 不向第三方出售或转让用户数据（模型提供方只是为了生成回答而处理数据，属于允许的用途）。
- 不把用户数据用于与扩展单一用途无关的目的。
- 不把用户数据用于判断信用或放贷。

**Privacy policy URL**：`https://getvouch.fly.dev/privacy`

## Distribution

| 字段 | 填写 |
|---|---|
| Visibility | Public |
| Regions | All regions |
| Pricing | Free |

## Test instructions（给审核员看的）

```
No account is needed.

1. Open https://www.allbirds.com and go to any product page.
2. Click the Vouch icon in the toolbar. The side panel opens. If nobody has asked about this store in the last 24 hours, the panel reads the store's public catalog first, which takes up to a minute.
3. Ask: "Is this in stock in size 10, and what is the returns policy?"
4. The answer arrives with a "claims verified" chip. Click it to see the receipt.

Navigating to a different website makes the panel say it has lost sight of the tab until the icon is clicked again. That is intended: the extension only holds activeTab.
```

## 上架后可能被问到的问题

- **“为什么要 activeTab？”** 用上面的权限说明回答即可。
- **“隐私政策里没有提到某类数据。”** 对照 `https://getvouch.fly.dev/privacy` 和上面的 Data usage 表，两边必须一致。改了一边，另一边也要改。
- **名称里的 “Shopify”。** 现在只在描述里以“适用于 Shopify 店铺”的方式出现，并带有无关联声明，这是商店允许的描述性用法。不要把 Shopify 放进扩展名称。
