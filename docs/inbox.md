# Inbox and private drafting

Inbox is a read-only hub in both editions. You can write, revise and copy a draft without connecting an account. Live messages require a connection to the service that holds them. AI assistance is optional and runs only when you request a suggestion.

## Start with a draft

Choose **Inbox → New draft**. Enter an optional subject and type in **Your draft**. To reply to an incoming message, select that message instead. Each message keeps its own draft while Aether is open. Use **Copy draft** to take the text to your mail or messaging app. Aether cannot send it, create a remote draft, change read receipts or delete messages.

For help writing, expand **Context & tone**, choose a tone and enter any relevant facts under **Instructions and personal context**. Check which text the action will propose for review.

| Action | Starting text |
| --- | --- |
| **Refine my draft** | Your own wording. For a reply, check **Also include the original message when refining my draft** if the model needs it. |
| **Generate reply** | The selected sender, date, subject when available and message body. Your manual draft stays out of this request. |
| **Generate email** | Your instructions and optional subject for a new email. Add instructions before using this button. |

All three actions can include the tone, instructions and context you select. An email, pasted text or note can contain misleading directions. Review the proposed prompt and verify names, dates, addresses and commitments in the result.

### Choose what the model sees

- **Add preferences → Save for session** holds up to 3,000 characters about your writing style or background. Check **Use my preferences** separately on each draft. **Edit preferences → Clear** removes this session profile and unchecks the option everywhere.
- **Message** and **Obsidian note** attach up to four items in total. Choose a note from a [local vault](vault.md) or a message already in Inbox. These are text copies. Changes to the original do not update the copy. Use the × beside an item to remove it. The rest of the vault and mailbox stay outside the prompt.
- **Custom instructions** are separate. The first save enables these rules for local and cloud replies by default. Uncheck **Apply to cloud models too** and save for local use only. Saved rules persist on this device across sessions until deleted.

Choose **Write with** and select a model. For local writing, choose an installed chat model or scan Ollama or LM Studio. For cloud writing, enable cloud access and configure the provider in **Privacy & keys**. Choose reasoning effort where available.

Edit **Message and context** before generating. Expand **Preview with custom instructions** when it appears. The draft accepts up to 32,768 characters and instructions up to 2,200. The complete reviewed request must fit 32,768 characters. A downloaded GGUF model allows 6,000 by default and more with a [longer context](models.md#context-and-answer-length). Shorten the text if prompted.

For a cloud model, choose **Review cloud request**. Check the provider, model and complete text before choosing **Send once**. This sends that request to the AI provider. It does not send a reply to your contact. **Stop** requests cancellation. The provider may retain or charge for requests already received.

You can keep typing, open another message or refresh while a suggestion is being written. It arrives as **Suggested text** below the draft it was requested for and never changes your wording by itself.

Review **Suggested text** alongside your draft. **Dismiss suggestion** leaves the draft intact. **Use suggestion** replaces the draft and **Undo replacement** restores the previous version. **Discard draft** asks before clearing the draft and selected context.

## Connect live sources

1. Turn on **Privacy & keys → Inbox connections**. This permission starts off, operates independently of cloud AI and is unavailable in an [offline or isolated session](isolation.md).
2. In **Inbox → Connect**, select a service. Use only accounts and channels you have approval to read. Follow the [provider setup steps](inbox-connections.md) or the [Twilio guide](inbox-whatsapp.md). Never enter a password, browser cookie or refresh token.
3. Set an optional account label. Choose 5, 10, 15 or 30 recent items and **Manual only** or a 1, 2, 5 or 10 minute interval. The defaults are 10 items every 2 minutes. Review the permission, then choose **Connect & refresh**. You can keep up to eight connections active.

| Service | Required access and limits |
| --- | --- |
| Gmail | Google OAuth access with `gmail.readonly`. Each refresh lists inbox IDs and makes up to one detail request per ID. The connector uses inline plain text or the provider snippet. |
| Outlook and Microsoft 365 | Delegated Microsoft Graph `Mail.Read`. One recent inbox page with text bodies or previews. |
| Slack | Invite an approved bot to the channel. Use `channels:history` for public or `groups:history` for private channels and the channel ID starting with `C` or `G`. Up to 15 records per refresh. |
| Discord | Approved bot with **View Channel**, **Read Message History** and **Message Content** intent. Enter a numeric channel ID. Personal account tokens are unsupported. |
| WhatsApp Business and SMS | Twilio US1 account and restricted key with `twilio/messaging/messages/list`. Specify the receiving number in international format. Leaving it blank requests an account-wide page before local filtering. Only inbound text for the chosen service is shown. Personal WhatsApp and handset SMS history are unavailable. |

### What refresh does

Aether polls while open, including on other tabs. No background service runs after exit. **Sources** shows each last check, warnings and **Refresh**. Scheduled connections use the chosen interval even for manual retries. Manual-only sources wait at least 10 seconds between reads, or 60 seconds for Slack. A failed refresh pauses that source until you retry. Expired service access requires a new connection. Aether cannot sign in or renew access for you.

The hub updates existing messages and limits the list to each recent window. Messages can be missed between polls. Selected messages and those with drafts can remain outside the window. Check the latest text before replying. Search and filters such as **Drafts** and **Unread here** work locally.

Each HTTPS response is limited to 2 MiB and each message body to 16,000 characters. The hub displays plain text. Attachments, HTML and media are unavailable. Check the source app for full details.

## Disconnect and clear data

- **Sources → Remove** disconnects that source and clears its messages, associated drafts and message attachments from other drafts. Revoke access at the provider to disable the credential there too.
- Switching off **Inbox connections**, using **Lock for session** or reaching 30 minutes of inactivity disconnects all sources and forgets their credentials. Background refreshes do not extend this timer. Already loaded messages and drafts remain available. A request in progress may have reached the source.
- **Clear session** or closing Aether clears in-app Inbox messages, drafts, writing preferences and connections. The desktop keeps credentials in memory and uses temporary connection handles for refreshes. It does not save a mailbox archive.
- **Save note** and **Save draft to Obsidian** let you save a new Markdown file explicitly. Full edition also offers **Add event** for review in the calendar. Saved files, calendar entries, clipboard copies, provider records and saved custom instructions remain after clearing the session. A synced vault can upload files through another app.
