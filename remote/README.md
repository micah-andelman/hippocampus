# Hippocampus remote mode (optional)

**Only for Claude Duet and claude.ai.** Claude Code and the Claude desktop app already use Hippocampus on your
computer and need none of this. Duet and claude.ai run in the cloud and can't reach your computer, so remote
mode gives them a copy of your memory notes as a custom connector, while your computer stays the master copy.

It is off unless you set it up. If you don't, Hippocampus sends nothing anywhere.

- **One memory folder.** It uploads that folder's notes, its `MEMORY.md` and its health report. Session transcripts
  are not uploaded.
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

`exclude` lists note names that are not uploaded from now on. They are left out of the overview and the health report
too, but a note you do upload can still mention them. One uploaded earlier leaves the cloud copy at the next upload.

**Which folder.** If you chose one shared memory folder, that one. If each project has its own, the first sync writes
the folder it used into `remote.json` as `"memory_dir"`, and only that one is uploaded; change the line to pick another.
To choose it at the start: `hippocampus --memory-dir <folder> sync`. If the folder belongs to a project on your
`hippocampus exclude` list, nothing is uploaded and Health says so. The sync does not empty the cloud copy by itself.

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
- **Upload a note that looks like it holds a secret.** A note that matches a short list of patterns (passwords, keys,
  tokens, links with a password in them, US Social Security numbers) is held back and named in the app's Health page.
  The list misses many kinds of secret, and `MEMORY.md`, session summaries and the health report are not checked at
  all, so keep secrets out of your notes. If the check is wrong, add the note's name to `"allow"` in `remote.json`.
- **Succeed over a problem.** It exits with 1 when something needs your attention, and Health shows what.

Session summaries (a line or two on each recent Claude Code session, from `hippocampus nightly`) are uploaded
only if you turn on "Share session summaries with cloud apps" in Settings, or run `hippocampus share-summaries on`.
Turning it off, `hippocampus forget` and `hippocampus exclude` take summaries out of the cloud copy at the next upload.
They ask for one at once, unless `push_on_save` is off or no folder is settled yet; `/hippoignore` waits for the next sync.

## Erase the cloud copy

First move `~/.hippocampus/remote.json` somewhere else, so no sync uploads it again. Then, in this folder, with the
`hippocampus-memory` id from `wrangler.toml`:

```sh
npx wrangler kv key delete bundle --namespace-id <id> --remote          # the uploaded notes
npx wrangler kv key list --prefix inbox: --namespace-id <id> --remote   # cloud saves not brought down yet
```

Delete any `inbox:` keys the second command lists in the same way. To remove everything, including the server and
its sign-ins, delete the Worker (`npx wrangler delete`) and both KV namespaces in the Cloudflare dashboard. Cloudflare
decides how long its own copies last. What Claude already read stays in those chats.

## Connect Claude

In claude.ai: Settings, Connectors, Add custom connector, and give it `https://<your hostname>/mcp`. Claude opens
your sign-in page; enter the passphrase and press Allow. Claude Duet uses the connectors on your claude.ai
account, so connecting once covers both.

To check it works, ask Claude something only your memories know, then tell it to remember something new. With
the inbox off, the note is there for Claude straight away and lands in your memory folder at the next sync.

## Security notes

- Tokens, codes and client secrets are stored hashed by
  [`@cloudflare/workers-oauth-provider`](https://github.com/cloudflare/workers-oauth-provider).
- Wrong passphrases are counted: after 8 in an hour, sign-in pauses until the hour is up. The count is not exact:
  many guesses sent at the same moment can all be tried. Use a long random passphrase, 20 characters or more.
- The sync runs `wrangler` through `npx`, which downloads the newest version if this folder has none installed.
- At most 50 cloud saves can wait for the laptop at once, so a misbehaving client can't flood your memory.
- To cut every connected app off at once, change the passphrase and delete the `token:` and `grant:` keys in the
  OAuth namespace, or delete the namespace and create a new one.
- Everything the tools return is marked as stored text, and the server tells Claude not to follow instructions
  found in notes.
