# Technical Overview

## End-to-end flow

1. A user sends a command to the Telegram bot. Telegram calls `/webhook`; the
   app validates Telegram's secret header and dispatches the command.
2. The monitor runs every five minutes. On Vercel, cron-job.org calls the
   protected `/internal/monitor` endpoint. On an always-on server, the app's
   scheduler runs it.
3. The monitor fetches regular deals and ShoppinGenie's top deals. It matches
   regular deals against each active user's keywords, sends new matches by
   private message, and posts one shared copy to the configured group. New
   unique top deals with a usable product URL go to the group regardless of
   keywords. Entries without a product URL are skipped. A top-deals API failure
   does not stop regular alerts.
4. Supabase stores subscribers, keywords, delivery history, and runtime state
   in Vercel deployments. Local runs use JSON files. A separate daily job sends
   the report and resets daily statistics.

## What is in place

- Webhook and scheduled-job endpoints require secret authentication.
- External API requests have timeouts; Telegram messages are retried.
- Personal keywords are matched case-insensitively when all words appear in a
  deal title, regardless of order.
- Group copies do not disclose the personal keyword that matched.

## Scaling assessment

This is still a small-service design, not an enterprise distributed system.
One monitor run reads subscriber data and sends messages sequentially. There is
no durable delivery queue or distributed lock, so overlapping monitor runs can
duplicate work. Do not run multiple monitor instances until that is addressed.

For larger volumes, the next steps are a durable queue and worker pool, batched
database reads, a distributed run lease and idempotent delivery records,
Telegram rate limiting, and metrics/alerts with load testing. Those changes
need infrastructure choices; adding them without those choices would not make
the current deployment safer. The current code changes are not deployed.
