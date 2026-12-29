# WhatsApp Business and SMS through Twilio

Aether can read recent incoming text from a Twilio account you control. Choose WhatsApp Business or SMS as separate Inbox connections. This requires network access to Twilio. Personal WhatsApp chat history and the phone's SMS database stay outside this integration.

## Prepare a dedicated read-only key

1. Use a Twilio account or subaccount whose messages you are authorized to view. For WhatsApp Business, [register the business number with Twilio](https://www.twilio.com/docs/whatsapp/self-sign-up). For SMS, use a Twilio number that already receives SMS. Confirm that incoming messages appear in that account's Twilio logs.
2. In Twilio Console, open **API keys & tokens**, select the US region (US1), and [create a Restricted API key](https://www.twilio.com/docs/iam/api-keys/keys-in-console). Use a dedicated key per connection so you can revoke each independently.
3. Grant only `twilio/messaging/messages/list`. This is the permission for listing recent messages in [Twilio's messaging permissions table](https://docs-resources.prod.twilio.com/documents/Twilio_Restricted_API_Keys_Permissions_-_Messaging_Permissions.pdf). Leave individual-message reads, media access, sending, updates, deletion and account administration disabled.
4. Record the API key SID and one-time secret in your password manager. Keep the Account SID for the same account handy. The connector checks the credential format locally. It cannot verify which permissions the key has. If you cannot create a Restricted key in your region, leave the connection disabled.

## Connect in Aether

Open Inbox and choose the Twilio service. Supply the Account SID beginning with `AC`, the API key SID beginning with `SK` and that key's secret. Keep your primary account Auth Token out of Aether. The connector uses [HTTP Basic authentication over HTTPS](https://www.twilio.com/docs/usage/requests-to-twilio) with the key SID and secret.

**Specify the receiving number whenever possible.** Enter your Twilio number in international form, for example `+12025550100`, without spaces or a channel prefix. Aether adds `whatsapp:` automatically for WhatsApp Business. The provider receives a `To` filter and Aether checks the recipient again locally.

**Leaving the number blank requests an account-wide page.** That page can contain outgoing messages, other numbers and other messaging channels before local filtering. The list permission itself covers the account. Use a dedicated subaccount if you need provider-enforced separation.

## What a refresh does

Each refresh performs one HTTPS GET to the [Twilio Messages list](https://www.twilio.com/docs/messaging/api/message-resource#read-multiple-message-resources) at `api.twilio.com`. Aether requests the chosen number of recent records, from 1 to 30, and checks account, inbound direction, sender and recipient. The result can be shorter or empty because filtering happens after the page arrives. Aether does not follow pagination links, retrieve attachments, send replies or change webhook settings.

Only the message ID, sender number, source, date and text reach Inbox. WhatsApp captions can appear. SMS excludes multimedia messages. Missing or redacted text is skipped. Bodies are limited to 16,000 characters. Refreshing reads provider data without changing delivery or read status. Treat message content as untrusted, especially when asking a model about it.

For access errors, check the US1 account, key and list permission. For an empty page, check the receiving number and whether recent inbound messages have visible text in Twilio. Disconnect in Aether when finished. Revoke the dedicated key in Twilio Console to disable it at the provider.
