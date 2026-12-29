# Market data for paper research

[Market research](market.md) starts with a question. Approve a public lookup in the plan or choose **Practice data**. The **Charts & journal** tab also offers **Synthetic example**. Its practice prices and volumes are generated on your device. They follow the selected interval and carry current calendar timestamps so you can explore the chart. They contain no observed market prices and cannot support performance claims.

The market data reader has no broker account, wallet, trading credentials or order endpoints. A price lookup alone cannot start a trade or model request. A research plan can authorize both data collection and specific AI calls. Model analysis can be wrong. Verify market observations independently before relying on them.

## Choose a source

**Local CSV** is an optional historical chart tool. The automatic research team never asks for or reads a CSV. The chart works offline. Select the corresponding asset and interval, then choose a CSV file or paste a table. The selected asset is your label for the series. Aether cannot verify that the values belong to that asset. Loading the table updates that asset and interval for this session.

**Coinbase** requires **Market data** permission. Approve the permission from the research plan or enable it under **Privacy & keys**. On **Charts & journal** review the pairs and refresh frequency. Choose one refresh, every 5 or 15 minutes, or hourly. Leaving the view or changing the source, watchlist or interval stops scheduled refreshes. You can also turn Market data off in privacy settings. Requests already sent may reach the service.

Choose one to six USD pairs from BTC, ETH, SOL, ADA, AVAX, DOGE, LINK, LTC, XRP and BCH. Aether requests one page of [Coinbase Exchange historical candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) per pair. Coinbase receives the product, interval and UTC date range. Public endpoints can see your IP address and timing. Model API keys, local CSV data and notes are excluded.

**Optional sentiment** requests one [Crypto Fear & Greed Index value from Alternative.me](https://alternative.me/crypto/fear-and-greed-index/) using the operator’s public API. The reading ranges from 0 to 100, with a low value indicating more fear. It reflects broad crypto sentiment with a Bitcoin focus. The same index applies across the watchlist. It can differ from sentiment around a particular asset. A reading older than 36 hours is marked stale. Keep the Alternative.me attribution with the value if you share it. Review the providers’ usage terms before publishing data.

**Optional news** reads a single [CoinDesk feed](https://www.coindesk.com/arc/outboundfeeds/rss/). The app reads dated titles only, excludes future articles and ranks matches by the selected assets. Up to four matching titles and UTC timestamps can enter a research packet. A title can be unrelated to the price action. No article link, image, description or external reference returned by a feed is fetched. Treat source text as untrusted.

## Connections

Direct verified HTTPS is the default. The direct reader checks for public network addresses, ignores proxy settings and restricts destinations to the Coinbase Exchange, Alternative.me and CoinDesk endpoints. If a network requires a proxy, open **Review research plan → Connection settings**. **Use my system’s HTTP proxy for these public feeds** uses the system HTTPS proxy setting for this round. Follow-ups display the previous choice for review. New threads default to direct mode. The proxy must support HTTP CONNECT without authentication. It can see which host you contact. Certificate verification and fixed feed destinations still apply. A failure does not cause an automatic switch between direct and proxied access.

This option affects the research plan alone. It cannot forward a cloud AI prompt, provider key or mailbox request. The separate chart refresh tools use direct HTTPS. Network lock and Linux kernel isolation block both routes.

## Optional chart table

Use a UTF-8 comma-separated file of at most 64 KiB. The header must contain these six fields in order. The following excerpt shows three rows of invented data. A complete import needs at least 21 finished bars.

```csv
time,open,high,low,close,volume
2025-01-01T00:00:00Z,101.00,104.50,99.00,103.50,1200
2025-01-01T01:00:00Z,103.50,106.00,102.00,104.75,1500
2025-01-01T02:00:00Z,104.75,105.50,101.25,102.25,1600
```

- Include up to 300 rows. Rows can arrive in either order. Aether sorts by opening time and keeps the latest 90 completed bars.
- Each timestamp is the start of a candle. Use Unix seconds or a UTC ISO timestamp with `Z` or `+00:00`. Daily imports also accept `YYYY-MM-DD`. Hourly timestamps must fall on an exact UTC hour, daily timestamps at midnight UTC.
- Supply USD prices and traded volume in units of the base asset. Use a decimal point and no currency signs or thousands separators. All prices must be positive. The high and low must bracket both the open and close. Volume may be zero.
- Aether rejects duplicate timestamps, future values, misaligned rows and invalid numbers. A bar still in progress is ignored. Missing intervals stay missing.

## Reading the chart

**As of** refers to the closing time of the latest completed candle. Public snapshots contain 50–90 completed bars. The exchange can omit intervals without trades. If fewer than 50 complete bars arrive, that pair reports an error and other pairs can still load. The chart is marked stale when its latest closing time is earlier than the last complete interval according to your device clock. Check the UTC time on your device if the data appears delayed.

**Change** compares the latest close with the preceding interval's close. **Volume ratio** divides the latest completed volume by the arithmetic mean of the previous 20 completed volumes. For instance, a latest volume of 300 after an average of 100 gives 3×. Gaps in the relevant comparison window make that metric unavailable. A zero average also disables the ratio. A volume alert only indicates that a threshold was met.

Redirects, compressed payloads and oversized responses are rejected. If a service fails or rate-limits you, wait before refreshing or switch to a local source.

Run `python -m unittest tests.test_market tests.test_headlines tests.test_market_transport` with the desktop dependencies installed. Tests cover the privacy gate, offline operation, candle validation, stale and missing data, cancellation and simulated provider responses without contacting any market service.
