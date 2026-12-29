# Privacy & keys

Both editions start with external access off. Open **Privacy & keys** from the sidebar or select the access indicator at the top of the window. Using an installed model does not require a cloud account.

## Change settings by keyboard

Use **F6** or **Shift+F6** to move between panes. **Tab** moves between controls. Press **Space** to change a switch and **Escape** to cancel a review. After confirming, listen for the switch state or check the access indicator. Aether ignores repeat activations while it saves the change. If the response is interrupted, it asks the desktop service for the current setting.

Editing a different permission leaves unrelated key fields and expanded sections open. Turning Cloud APIs off clears the provider fields and session keys. Leaving the page discards unsubmitted keys. Permission reviews close when the session’s external access expires.

## Choose what can leave the app

| Switch | What it enables | What it keeps separate |
| --- | --- | --- |
| Cloud APIs | Requests you approve to OpenAI, Claude or Gemini, including provider model lists | No Inbox refresh, market feeds or model downloads |
| Model downloads | Public Hugging Face searches, repository metadata and approved model transfers | Hardware readings stay on your device |
| Inbox connections | Read-only refreshes for accounts you connect, on demand or at your chosen interval | AI drafting requires a separate model selection and cloud review |
| Market data | Approved public price, sentiment and news requests | No trading access. AI receives data only through a reviewed research request |

Expand **Cloud access by feature**. Choose **Block** for any feature that should stay local, such as Inbox drafts, Obsidian writing, Studio images or the Journal in Full. A block cancels pending cloud work for that feature and invalidates outstanding approvals. Blocking Inbox drafts still permits read-only Inbox refreshes if you enabled those separately.

Moving a draft between tools stays local. If you then request a cloud response, the destination tool's permission applies. For example, a draft moved from Inbox to Committee uses the Committee permission when you submit it.

**Ask first** restores the review step. It never enables Cloud APIs on its own. These choices last for the current workspace session. Turning Cloud APIs off clears the active keys and cancels cloud requests. A cancellation cannot recall text already sent or reverse provider charges.

## Connect a provider

1. Turn on **Cloud APIs** and confirm. Enter your own provider API key in the matching password field.
2. Choose **Add key**. This connects the key for this session only. To disconnect just that provider, use **Remove session key** beside its field.
3. Expand its chat models to choose a built-in suggestion, add a model ID or approve a provider lookup. See [cloud model choices and effort](cloud-models.md).
4. Choose your model in the feature you want to use. Check the recipients, settings and text before approving.

### Optional OS credential storage

If the app detects a supported system store, expand the provider’s entry for that store. The options are Windows Credential Manager, macOS Keychain and Linux Secret Service. Linux needs the system `libsecret-1` library, a local D-Bus session and an available Secret Service keyring.

- **Save a copy** writes the connected key to the OS store. Confirm replacement of any saved copy for this provider and profile.
- **Load saved key** connects the saved copy for this session after confirmation. Aether never loads a saved key on startup or displays its value. The OS may also request permission or an unlock.
- **Delete saved key** removes the saved copy and disconnects the current session key for this provider. You can delete a saved copy with Cloud APIs off. To revoke the key itself, use the provider’s account controls.

Aether uses the active profile’s identifier and provider to select the OS record. The OS account controls access. Other software running under that account may also have access. Saved copies survive **Clear session**, external permission lock and app restarts. Delete them before discarding a profile or uninstalling. These controls are for AI provider keys only. Inbox tokens stay in memory.

If a store is unavailable, locked or fails, use a session key. Aether has no plaintext file fallback. A failed load does not silently connect another provider.

## Review and redact a prompt

1. Select a cloud model and start the request. Check each listed provider, destination hostname, model, selected effort or voice, and the exact prompt. Global instructions that apply to the request appear in the preview.
2. For an optional local scan, choose **Check sensitive data**. Aether looks for patterns such as email addresses, phone numbers, credentials, some IDs, long card numbers and IPv4 addresses. The check makes no network call. It can miss sensitive details and flag ordinary numbers. Review the entire prompt yourself.
3. Choose **Apply redactions** to use the proposed placeholders, or **Keep current text**. **Edit text** lets you make your own changes. Choose **Review edits** and read the final copy. **Restore original** discards your changes.
4. Choose **Send once**, or cancel. No cloud request starts while an edit or redaction preview is awaiting your choice.

Edits in a single-send review apply to that outgoing copy. Your original draft, notes, custom instructions and local model inputs remain separate. If several cloud recipients share the same prompt, one edit applies to the group shown above it. Committee recalculates a configured budget after edits. Each approved cloud call is bound to its feature, provider, model, settings and reviewed text. A new send needs a new review.

### Market research

Review the team, symbols and sources. You can edit or check the question and selected discussion excerpts before approving the round. These edits apply to all roles in that round. Check symbols and sources separately because editing the question in the review does not reselect them.

- Select **Show the exact prompt before each cloud call** to inspect and optionally edit each completed prompt, including the newly fetched evidence and any earlier replies.
- Alternatively, explicitly allow one round. This approves the listed recipients and role settings once. New market observations arrive after approval. The Skeptic and Chief can receive up to 480 characters from each earlier reply, including local replies. Select individual reviews if you need to see those excerpts before they leave the device.

Any follow-up or retry requires a new approval. AI-generated information cannot be taken as financial advice.

## Check destinations and stop access

**Request monitor** shows the latest 100 external HTTP attempts made by Aether, with a local time, feature, destination hostname and route. It refreshes while open. Filter by feature or choose **Refresh**. An entry can represent a connection that failed before sending, a polling request or an approved download redirect. It does not prove a provider received a particular message.

The monitor excludes prompts, account identifiers, API keys, URL paths, query strings, proxy addresses and response bodies. **Clear monitor** removes its entries without stopping work. **Session activity** separately lists actions such as key changes. **Clear session** removes both lists and disconnects active services.

**Lock for session** disables new external requests in Aether until restart. It cannot restrict independently running Ollama, LM Studio, ComfyUI or other processes. For stronger isolation, see [network isolation and offline launches](isolation.md).
