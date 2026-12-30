# Private-first reviews in Hermes on a Mac

Keep **qwen4-fp8** selected in Hermes. The Spark is the primary agent.
For a self-contained technical or creative request at the start of a chat,
the plugin checks the text locally, then asks Qwen to classify its privacy.
It offers ChatGPT for technical advice and Grok for social copy. These are
topic preferences, not a measured accuracy ranking. Ordinary follow-ups
stay with Qwen unless you explicitly ask for another review.

## Using it

| Start a message with | What happens |
|---|---|
| `local:` | Skip the external review for this request |
| `route:` | Evaluate a new standalone public question, including on a follow-up |
| `codex:` or `chatgpt:` | Suggest ChatGPT |
| `grok:` | Suggest Grok |
| `cross-check:` | Offer to send the same standalone question independently to both |
| `routing help` | Ask Qwen to show a reminder |

For example, try `cross-check: Compare PLA and PETG for a printed desk organizer.`
Put the whole question in that message. The reviewer gets no earlier messages.
The Mac dialog shows exactly which text will be submitted. **Keep Local** is
the default. No response within 45 seconds also keeps it local. One approval
covers only this text and the selected provider or providers. The service uses
the subscription sign-ins already configured in this Hermes profile.

Qwen receives any returned drafts as untrusted context for this turn and is
asked to check the claims and explain disagreements. Each external reviewer
sees only the approved text. Neither sees the other's answer. The review
turn blocks agent tool calls. Request local actions in a separate turn.
Partial or failed reviews leave Qwen to answer with what it has.

## Scope and limitations

- Check the preview carefully. A local classifier and pattern checks can
  miss personal data. Keep private work local and never approve private text.
  The plugin skips non-text messages and rejects many sensitive patterns,
  paths, identifiers and ambiguous requests. Briefs are limited to 800
  characters, 1,200 UTF-8 bytes and six lines. The dialog can reject text
  that does not fit. A refused review cannot override these checks.
- Applies to interactive Qwen4 desktop, TUI and CLI requests. Directly
  selecting a cloud model, other plugins, web tools, automations and
  subprocesses are outside this mechanism. This is not a network firewall.
  The Spark remains the model for background tasks. No automatic fallback.
- The 120-second callback timeout is a Hermes profile setting shared by
  plugins. The default was 30 seconds. The longer allowance covers privacy
  checks, the preview and two parallel reviewers. Provider timeouts after
  approval do not retract content already sent.
- No application bundle files or Spark services need modification. This
  pilot relies on the existing authenticated local Spark bridge, the per-user
  local key in Application Support and both Hermes subscription sign-ins.
  Recheck the integration after Hermes changes its Python provider APIs.

## Install on an already configured pilot Mac

Tested with Hermes Agent 1.1.2 and Apple's command line developer tools.
Run in this directory with the same Mac account that uses Hermes. Back up
the profile configuration. The following assumes a new plugin directory.

```bash
set -eu
umask 077
target="$HOME/.hermes/plugins/prime-router"
mkdir "$target"
install -m600 prime-router/plugin.yaml prime-router/__init__.py "$target/"
swiftc Review.swift -o "$target/Review"
chmod 700 "$target/Review"
hermes config set plugins.hook_callback_timeout 120
hermes plugins enable prime-router
```

Run `python3 -m unittest test_router.py` under Python 3.11 or newer to check
the offline routing rules. To roll back, use `hermes plugins disable prime-router`
and restore the previous callback timeout. On the initial Mac the setting
was absent, so removing that one key restores the default. Preserve unrelated
changes. Disabling the plugin leaves the Spark bridge and provider logins intact.
