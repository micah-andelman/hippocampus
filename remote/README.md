# Hippocampus remote

Your memories, available to Claude in the cloud (claude.ai, Claude Duet, the Claude mobile apps) as a custom
connector, while your laptop stays the master copy.

- **Memories only.** Session transcripts never leave your computer.
- **Read anywhere, write through you.** Cloud Claude can read and search your notes. When it wants to save one,
  `memory_propose` puts it in your approval inbox; nothing changes until you approve it in the Hippocampus app.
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
| `memory_propose` | Queue a new or replacement note for your approval |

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
python remote/sync.py          # pull proposals into the inbox, then upload your notes
python remote/sync.py push     # upload only
python remote/sync.py pull     # pull proposals only
```

Run it on a schedule (Task Scheduler, cron, launchd) so the cloud copy stays fresh; hourly is plenty. It uses
your own `wrangler` login, so there is no extra token to manage.

## Connect Claude

In Claude: Settings, Connectors, Add custom connector, and give it `https://<your hostname>/mcp`. Claude opens
your sign-in page; enter the passphrase and press Allow.

## Security notes

- Tokens, codes and client secrets are stored hashed by
  [`@cloudflare/workers-oauth-provider`](https://github.com/cloudflare/workers-oauth-provider).
- Wrong passphrases are counted: after 8 in an hour, sign-in pauses until the hour is up.
- At most 50 proposals can wait at once, so a misbehaving client can't flood your inbox.
- To cut every connected app off at once, change the passphrase and delete the `token:` and `grant:` keys in the
  OAuth namespace, or delete the namespace and create a new one.
- Everything the tools return is marked as stored text, and the server tells Claude not to follow instructions
  found in notes.
