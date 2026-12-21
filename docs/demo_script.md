# Demo video script (90 seconds)

Goal: show that the Monday report arrives by itself, that every number can be traced, and that the dashboard says the same thing.
Record at 1080p. Before recording: run the weekly workflow once so the inbox, the dashboard and `dw.AI_INSIGHTS` hold the same week.

| Time | On screen | Voice-over |
|---|---|---|
| 0:00-0:10 | Inbox, the unopened "Weekly sales report: revenue down 11.0%..." mail | "It's Monday, 8 a.m. Nobody on the team prepared a report, but one is already here." |
| 0:10-0:30 | Open the mail. Scroll slowly: KPIs, What happened, Recommended actions | "Revenue fell 11% against the last four weeks. The analyst says why: most of it is volume, the West region drove half of the decline, and three actions follow: who to call and what to reorder." |
| 0:30-0:42 | Scroll to "Customers who stopped buying" and "Stock under 10 days" | "ABC Ltd. has not bought for six weeks. It used to spend almost 17 thousand dollars a week. Four products run out before a new delivery could arrive." |
| 0:42-0:55 | Power BI page 1 (AI commentary box), then page 2 (PVM waterfall) | "The same analysis feeds Power BI. The waterfall splits the change into price, volume and mix, and the breakdown shows the customers and products behind it." |
| 0:55-1:05 | Power BI page 3: risk table and the forecast line | "A LightGBM forecast estimates the date each product runs out. In the backtest its weekly error was 22% lower than simply repeating last year's same week." |
| 1:05-1:15 | Split screen: the computed facts next to the mail text, a number highlighted in both | "The AI never computes. Python calculates every figure, Claude only writes the sentences, and a number gate checks each number in the text. If one does not match, the mail goes out with figures only." |
| 1:15-1:25 | n8n canvas: Schedule → Run analyst → Anything to send? → Gmail | "n8n runs it every Monday, and a shorter alert run on weekdays. It only reads the ERP and never writes back to it." |
| 1:25-1:30 | README with the results table | "Synthetic data, measured results, and the code is on GitHub." |

## Shots to prepare

1. Inbox with the latest weekly mail (blur the address).
2. Power BI Desktop, pages 1-3, after Refresh.
3. A terminal with the computed facts (`uv run python -m analyst.pvm`) next to the mail.
4. n8n with the weekly workflow open.

## Do not show

- `.env`, the n8n credential window or the Google Cloud console.
- Any real e-mail address.
