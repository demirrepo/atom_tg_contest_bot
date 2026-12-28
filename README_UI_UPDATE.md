# Atom Telegram Contest Bot — UI Refresh

This package is based on the optimized Atom project and refreshes the bot's Telegram presentation.

## What changed

- Consistent Uzbek-language message layouts, headings, spacing, and relevant emojis.
- Improved welcome, channel-join instructions, phone-sharing prompt, referral-link message, and personal score display.
- Medal-style TOP 10 and final TOP 5 leaderboards.
- Improved +1 / -1 referral notifications, including the updated total score.
- Improved admin panel, contest start/stop confirmations, participant ranking, CSV export caption, and broadcast progress/results.
- HTML formatting is enabled globally; user/database-provided names are escaped before being inserted into messages.
- `.env.example` contains placeholders only. It does not contain live credentials.

## What was not changed

- Referral scoring rules and +1 / -1 conditions.
- Channel membership requirements.
- Database schema and queries in `database.py`.
- Admin permissions and configured channel IDs.
- Dependency versions in `requirements.txt`.

## Deploying the update

1. Extract this archive.
2. Replace the corresponding project files in your existing GitHub repository with the files from `atomtgbot/`.
3. **Do not overwrite your private `.env` file** (it is not included in this archive).
4. Commit and push the changes to the same branch connected to Bot-Hosting (currently `main`).
5. In Bot-Hosting, open the deployment's **GitHub** tab and click **Pull now**, or click **Restart** while the bot is running. The repository's auto-pull-at-restart setting fetches the latest commit during a restart.

A GitHub push alone does not restart a running Bot-Hosting deployment. See the provider's GitHub deployment guide:
https://bot-hosting.net/docs/guides/clone-a-github-repository
