# Solana Meme Scanner (Telegram alerts)

A GitHub Actions-powered Solana token scanner. It checks new DEX Screener token profiles, evaluates pair age/liquidity/volume/transactions/buy-vs-sell activity, checks the RugCheck public summary, and sends Telegram research alerts. It never buys or sells tokens.

## Setup

1. Create a Telegram bot with BotFather and copy its token.
2. Open your bot chat and send `/start`.
3. Find your numeric Telegram chat ID using a trusted Telegram bot such as `@userinfobot`.
4. In GitHub, open this repository → Settings → Secrets and variables → Actions → New repository secret.
5. Add:
   - `TELEGRAM_BOT_TOKEN` = BotFather token
   - `TELEGRAM_CHAT_ID` = your numeric chat ID
6. Ensure the default branch is `main`.
7. Open Actions → Solana Meme Scanner → Run workflow to test.
8. The schedule checks approximately every five minutes. GitHub scheduled jobs can be delayed and are not real-time.

## Current aggressive filters

- Minimum liquidity: $8,000
- Minimum 1-hour volume: $2,000
- Minimum 24-hour volume: $15,000
- Minimum 1-hour transactions: 20
- Pair age: up to 24 hours
- RugCheck normalized score: 40 or lower
- Buy transactions must be at least equal to sells
- 1-hour price change must be no worse than -10%

These are starting filters, not guarantees of safety or profitability. Increase minimum liquidity/volume to reduce risk. RugCheck reports may be cached or unavailable; the scanner skips a token when a usable score is unavailable.

## Important limitations

- This is an alert-only scanner. It does not connect to a wallet, request a seed phrase, or execute trades.
- It scans the latest DEX Screener token-profile feed, not every token created on Solana.
- GitHub Actions scheduled runs are approximate, not instant. GitHub may delay scheduled workflows.
- Never put bot tokens, private keys, seed phrases, or API secrets in source files. Use GitHub Actions secrets.
- Public repository code is visible to everyone. GitHub Actions secrets are not exposed in the repository source, but do not print them in logs.

## Data sources

- DEX Screener public API: https://docs.dexscreener.com/api/reference
- RugCheck token report summary: https://api.rugcheck.xyz/v1/tokens/{mint}/report/summary
