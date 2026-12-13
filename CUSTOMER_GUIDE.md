# Customer Guide

## 1. Open the bot in Telegram

Open Telegram on your phone or computer. Search for `@CipherDealsAlertBot`, or
open this direct link: <https://t.me/CipherDealsAlertBot>.

Open the bot's **private chat** and tap **Start**. This sends `/start` and
creates your personal alert account. Your keyword list is empty to begin with,
so you will not receive keyword alerts until you add one.

## 2. Choose what deals you want

In that same private chat, send a command such as:

`/add Wooden table`

The bot checks deal titles about every five minutes. Matching ignores
capitalization. Every word in your keyword must appear in the title, but the
words can be separated or in a different order. For example, `Wooden table`
matches `wooden sturdy table`.

Use `/show` to see your keywords, `/remove Wooden table` to remove one, and
`/help` to see the commands. Commands for your personal list must be sent in
your private chat, not in the group.

## 3. Where alerts appear

Matching deals are sent to your private chat. The configured shared Telegram
channel also gets one copy of a matching deal. The shared copy does not reveal
who matched it or which personal keyword matched.

To join the shared Telegram channel, open
<https://t.me/CipherDealsAlerts> and tap **Join**.

Send `/stop` in your private chat to pause your personal alerts. Your keywords
are saved. Send `/start` again to resume.

## 4. Browse top deals

Send `/topdeals` in your private chat to see the current unique ShoppinGenie
top deals. This list does not depend on your keywords. New unique top deals are
also posted to the shared group on the regular schedule. Deals without a
product link are left out.
