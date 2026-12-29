# Connect a live inbox

Aether reads recent messages from accounts and channels you are authorized to access. Use **Inbox** and allow inbox connections in privacy settings. Select a provider and the smallest useful message count. Choose manual refresh or an interval of 1, 2, 5 or 10 minutes. Review the connection before enabling it. These sources need network access and cannot operate in an offline sandbox.

The inbox adapters only read. They cannot send mail or messages, create remote drafts, mark items as read, delete items, join channels or open attachments. If you ask a model for a reply, review which message text it will see. A cloud AI provider is a separate recipient from your inbox service. Messages may contain misleading instructions. Treat their contents as untrusted.

## Choosing credentials

Use a short-lived, least-privilege access token from an approved integration for your own account or from the bot you administer. Paste the token alone into the connection form. Aether supplies the authorization scheme. Do not enter your password, browser cookies, refresh token, ID token, OAuth client secret or an AI API key. Avoid sharing screenshots while setting up a connection. Keep all tokens out of source control.

An approved OAuth client or administrator must provide access. Aether does not sign into these services or renew tokens automatically. Reconnect with a new authorized token when the current one expires. Some bot credentials remain valid until rotated. Restrict their access at the provider and revoke them there when you finish.

### Gmail

1. In a Google Cloud project you control, enable the Gmail API. Configure an approved OAuth client and consent screen using Google's [installed-app OAuth instructions](https://developers.google.com/identity/protocols/oauth2/native-app). For managed accounts, follow the administrator's consent rules.
2. Authorize the user account with the [read-only scope](https://developers.google.com/workspace/gmail/api/auth/scopes) `https://www.googleapis.com/auth/gmail.readonly`. The metadata scope cannot return message bodies. The read-only scope grants mailbox-wide read access even though this connector requests only the inbox.
3. Supply that client's current access token. Leave the channel blank.

Each refresh asks `gmail.googleapis.com` for the latest inbox IDs and makes at most one [full-message read](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get) per ID. Choose a small count to limit API quota and traffic. The API can include inline images and file data in a full response. Aether only displays the first usable inline plain-text part, falling back to the provider's snippet when available. It skips oversized responses and never calls the attachment API.

### Outlook and Microsoft 365

1. Use an approved Microsoft Entra app registration and Microsoft's [authorization code flow with PKCE](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow). Ask the administrator for consent where required.
2. Request the delegated [Microsoft Graph permission](https://learn.microsoft.com/en-us/graph/permissions-reference#mailread) `Mail.Read` for the signed-in user. The basic read permission omits message bodies. Leave application-wide permissions, sending, writing and offline access off.
3. Supply the access token issued for Microsoft Graph. Leave the channel blank.

A refresh requests one page from `graph.microsoft.com` for the signed-in user's inbox. Graph is asked for text bodies and stable IDs. If a text body is missing, Aether uses the preview. No HTML rendering, attachment downloads or paging requests occur.

### Slack

1. Create or use a workspace-approved [Slack app](https://api.slack.com/apps). Under OAuth & Permissions grant a bot only `channels:history` for a public channel or `groups:history` for a private channel. Install it with workspace approval and invite it to the intended channel.
2. Copy the current bot access token from that authorized integration. Use token rotation if available.
3. In the channel details, copy the channel ID starting with `C` or `G`. Enter that ID in the channel field. Direct messages and channel names are unsupported.

Each refresh requests [conversations.history](https://docs.slack.dev/reference/methods/conversations.history/) from `slack.com`. Aether caps results at 15 and spaces requests for a connection at least one minute apart. Slack can enforce combined limits across apps or workspaces. Use a longer interval or one channel if throttled. Sender IDs appear as provided because Aether does not request a member directory or thread history.

### Discord

1. Create a dedicated bot in the [Discord Developer Portal](https://discord.com/developers/applications) and install it with a server administrator's approval. Limit access to the intended channel. Allow **View Channel** and **Read Message History**. Keep sending and server administration permissions disabled.
2. Enable the [Message Content privileged intent](https://discord.com/developers/docs/events/gateway#message-content-intent) where authorized. Discord may require review. Without it, message text is often empty.
3. Use the bot's current token. Personal account tokens are unsupported. Copy the channel's numeric ID using Discord's Developer Mode and enter it as the channel.

The bot reads one page of channel messages from `discord.com`. Empty text, attachments and embeds are skipped. Discord bot tokens can be long-lived. Reset the token in the portal to revoke it.

### WhatsApp Business and SMS

See [WhatsApp Business and SMS through Twilio](inbox-whatsapp.md) for the separate restricted key and account requirements.

## Draft a reply

1. Select a message and type in **Your draft**, or open **New draft** for an independent email. Switching messages keeps each draft separate for this session. If a message changes during a refresh, review its latest text before continuing.
2. Under **Context & tone**, choose a tone or add facts. **Use my preferences** includes your Inbox writing profile for that draft. Other messages and notes are included only when you attach them. Saved **Custom instructions** are a separate setting. Check the combined preview for any shared preferences.
3. **Refine my draft** works from your text. Check the option to include the original message if it should inform the edit. **Generate reply** works from the selected message and your instructions. It leaves your manual draft out of the request.
4. Choose the model and, where supported, reasoning effort. Review and edit the message and context. A cloud model requires confirmation of the exact request. Remove confidential details before continuing.
5. Read the suggested text beside your original draft. **Use suggestion** replaces your draft and **Undo replacement** restores the previous version. Verify recipients, dates and commitments before copying a reply to your mail or messaging app.

Scheduled refresh continues on other tabs while Aether is open. A provider error pauses that connection until you refresh it again. **Sources** lets you remove an account and its related drafts. Turning off Inbox access disconnects all accounts and forgets credentials while leaving messages and drafts available for the rest of the session. **Clear session** removes those in-memory copies.

## Limits and privacy

- One connection reads up to 30 recent items per refresh, with Slack capped at 15. Live updates use polling. Messages that arrive and leave that window between polls can be missed. The hub does not download full account history.
- Each HTTPS response is limited to 2 MiB. Each displayed message body is limited to 16,000 characters. Try fewer items if a response is too large. A missing plain-text body can leave only a subject or preview. Verify important details in the source app.
- Aether connects directly to fixed HTTPS API hosts with certificate and hostname checks. It ignores environment proxies and rejects private destination addresses and redirects. Networks requiring a proxy or private DNS override can prevent a connection.
- Connection credentials stay in session memory. Disconnect an individual source or clear the session when finished. A request already sent can still reach the provider. Provider activity logs and copied text are outside Aether's control.
- Test offline with `python -m unittest tests.test_inbox_remote tests.test_inbox_twilio`. For the desktop workflow run `python -m tests.inbox_smoke`. The tests use synthetic responses and simulated connections, including manual and scheduled updates, reviewed writing requests, cancellation and clearing.
