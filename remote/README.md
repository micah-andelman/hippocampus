# Hippocampus remote mode (optional)

**Only for Claude Duet and claude.ai.** Claude Code and the Claude desktop app already use Hippocampus on your
computer and need none of this. Duet and claude.ai run in the cloud and can't reach your computer, so remote
mode gives them a copy of your memory notes as a custom connector, while your computer stays the master copy.

It is off unless you set it up. If you don't, Hippocampus sends nothing anywhere.

- **Memories only.** Session transcripts never leave your computer.
- **Same rules as on your laptop.** Cloud Claude can read, search and save notes. Saves go straight into memory
  (and reach your laptop at the next sync), unless you have turned on the approval inbox in Hippocampus, in which
  case they wait there for you.
- **Yours alone.** Connecting takes your passphrase, and only the redirect hosts you list (by default claude.ai
  and claude.com) can connect at all.

It is a Cloudflare Worker (free plan is plenty) with two KV namespaces. This folder is TypeScript with npm
packages, unlike the rest of Hippocampus, because it runs on Cloudflare, not on your machine.

## Tools

| Tool | What it does |
|---|---|
| `memory_overview` | Your MEMORY.md index |
| `memory_search` | Keyword search over your notes |
| `memory_read` | One note in full |
| `memory_save` | Save a new or replacement note (or queue it, if the approval inbox is on) |
| `memory_review` | The health check from your computer: notes that look out of date or disagree |
| `recent_work` | Short summaries of your recent Claude Code sessions, only if you share them |

## Set up

```sh
cd remote
npm install
npx wrangler login
npx wrangler kv namespace create hippocampus-oauth
npx wrangler kv namespace create hippocampus-memory
cp wrangler.example.toml wrangler.toml      # fill in the two ids and your hostname
npx wrangler deploy
npx wrangler secret put OWNER_PASSPHRASE    # 12+ characters; you type it, nothing stores it in the repo
```

Then tell the sync script where your memory namespace is, in `~/.hippocampus/remote.json`:

```json
{ "namespace_id": "<hippocampus-memory id>", "exclude": [] }
```

`exclude` lists note names to keep off the server (they are left out of the overview too).

```sh
python remote/sync.py          # bring cloud saves down, then upload your notes (same as: hippocampus sync)
python remote/sync.py push     # upload only
python remote/sync.py pull     # bring cloud saves down only
```

Run it on a schedule (Task Scheduler, cron, launchd) so cloud saves come down; every 15 minutes is fine, because
nothing is uploaded when nothing changed. A save made through Hippocampus on your computer uploads within seconds
by itself (`"push_on_save": false` in `remote.json` turns that off). It uses your own `wrangler` login, so there
is no extra token to manage.

What the sync will not do quietly:

- **Lose a cloud save.** One with no section it can go under, or one for a note you also changed on your computer
  since the last upload, waits in the Hippocampus Inbox for you. Your computer's version is never written over.
- **Upload a secret.** A note that looks as if it holds a password, key or token is held back and named in the
  app's Health page. If the check is wrong, add the note's name to `"allow"` in `remote.json`.
- **Succeed over a problem.** It exits with 1 when something needs your attention, and Health shows what.

Session summaries (a line or two on each recent Claude Code session, from `hippocampus nightly`) are uploaded
only if you turn on "Share session summaries with cloud apps" in Health, or run `hippocampus share-summaries on`.

## Connect Claude

In claude.ai: Settings, Connectors, Add custom connector, and give it `https://<your hostname>/mcp`. Claude opens
your sign-in page; enter the passphrase and press Allow. Claude Duet uses the connectors on your claude.ai
account, so connecting once covers both.

To check it works, ask Claude something only your memories know, then tell it to remember something new. With
the inbox off, the note is there for Claude straight away and lands in your memory folder at the next sync.

## Security notes

- Tokens, codes and client secrets are stored hashed by
  [`@cloudflare/workers-oauth-provider`](https://github.com/cloudflare/workers-oauth-provider).
- Wrong passphrases are counted: after 8 in an hour, sign-in pauses until the hour is up.
- At most 50 cloud saves can wait for the laptop at once, so a misbehaving client can't flood your memory.
- To cut every connected app off at once, change the passphrase and delete the `token:` and `grant:` keys in the
  OAuth namespace, or delete the namespace and create a new one.
- Everything the tools return is marked as stored text, and the server tells Claude not to follow instructions
  found in notes.
