# IBKR Paper export field mapping

Export one account at a time. Keep the execution, order-status, open-position and NAV sections in separate files with headers. The mapper reads CSV, tab-delimited or semicolon-delimited text. Activity Flex can provide execution-level rows and TWS Trade Log can export a dated local symbol and an ID. Choose the TWS Extended Form, ID and Local Symbol options where available, and confirm the ID identifies an execution. [IBKR Activity Flex Trades](https://www.ibkrguides.com/reportingreference/reportguide/tradesfq.htm) · [IBKR TWS Trade Log](https://www.ibkrguides.com/traderworkstation/trade-log.htm)

| IBKR field or accepted heading | Normalized field | Reconciliation step |
| --- | --- | --- |
| IBExecID, IB Execution ID, ExecID, Execution ID, TWS ID | `exec_id` | Deduplicate exact executions. Conflicting records with the same execution ID require correction. |
| IBOrderID, OrderID, Brokerage Order ID | `order_id` | Recover a missing Order Ref only when the same ID provides exactly one reference in the combined input. Use a consistent ID namespace. |
| OrderReference, Order Ref | `order_ref` | Join directly to `ticket_id`. Blank or unmatched references enter the unattributed ledger unless recovered. |
| DateTime, or TradeDate and TradeTime, or TWS Date and Time | `trade_datetime_utc` | Compare execution timing to the replay source date and book P&L on the configured trading date. |
| Local Symbol, dated Symbol, or Conid / Symbol plus Expiry via lookup | `local_symbol` | Join each trade and position to the exact dated contract, including OLD and NEW roll contracts. |
| Expiry, Expiration, LastTradingDay | `expiry` | Retain expiry when supplied for audit and use it in the contract lookup when necessary. |
| Multiplier, Mult, or supplied contract-map multiplier | `multiplier` | Cross-check the broker and ticket multipliers against dated-market dollars per quoted price unit. |
| Buy/Sell, Action, Side | `side` | Normalize BUY, SELL and TWS BOT/SLD. Sign the quantity accordingly. |
| Quantity, Qty, Shares, Size | `qty` | Normalize as a positive quantity. Aggregate executions per order. |
| TradePrice, Price, Fill Price | `price` | Calculate volume-weighted execution price, slippage and execution-to-mark P&L. |
| IBCommission, Commission, Commissions, Comm | `commission` | Positive cost convention. Flex cash-flow signs reverse by default. TWS defaults to positive charges. Use `--commission-sign` to match the export. |
| CurrencyPrimary or Currency, IBCommissionCurrency when present | `currency` | Require a common ledger currency. Commission currency is checked when supplied. |
| Order Ref prefix `TEST-` | `is_manual_test` | Derive the flag and keep the executions, inventory and P&L in the manual ledger. |
| OrderStatus / Status | `status` | Identify cancelled, inactive and rejected orders and distinguish them from missing execution evidence. |
| WhyHeld, ErrorText / ErrorMessage | `why_held`, `error_text` | Preserve available rejection evidence with account IDs redacted. |
| OrderPlacementTime, OrderTime, Submitted DateTime | `submitted_datetime_utc` | Check submission date against the ticket-to-replay execution window. |
| Open Positions ReportDate, As Of, or explicit `--as-of` | `as_of` | Identify the end-of-day snapshot. Supply a dates file to certify a fully flat account when the export contains no rows. |
| Open Positions Quantity / Position and Side / Long/Short | `qty` | Compare signed broker quantity with fill-derived account quantity per dated contract. |
| CostBasisPrice, Average Cost, Avg Cost | `avg_cost` | Retain cost for position audit. Daily P&L uses dated closes to value overnight futures. |
| Change in NAV ToDate, ReportDate, Date | `date` | Attach a single-day closing NAV to the reconciliation date. |
| EndingValue, Ending NAV, Equity, Net Liquidation | `equity` | Compare closing account equity in the ledger currency. |
| DepositsWithdrawals, Internal Cash Transfers, IncomingOutgoingTransfers | `external_flow` | Subtract signed flows from NAV changes. Include each transfer once when preparing the source section. |
| Base Currency, FunctionalCurrency, Currency, or `--default-currency` | `currency` | Set the currency of daily NAV. Change in NAV may omit currency. |
| Account, AccountId, ClientAccountID, account alias and similar headings | Dropped | No raw account columns are emitted. Known account values and common IBKR account-ID strings are redacted from retained strings. |
| Description, OrderType, Exchange, other export metadata | Dropped | The normalized execution join uses dated symbol and Order Ref. Exchange and intended order type remain in the strategy ticket. |

The Open Positions export should be Summary level. Omit lot and subtotal rows. A dated symbol lookup CSV accepts `conid,symbol,expiry,local_symbol,multiplier` columns. Supply a Conid or exact symbol and expiry to translate root symbols. Multiplier lookup also works with a dated local symbol. Align marks, tickets and broker prices to the same quoted unit. [IBKR Open Positions](https://www.ibkrguides.com/reportingreference/reportguide/open%20positionsfq.htm)

Use one-day Change in NAV statements or genuine daily closing equity rows. Base NAV can include other trading, financing, taxes and FX effects. The account residual retains amounts that the supplied fills and external flows cannot explain. [IBKR Change in NAV](https://www.ibkrguides.com/reportingreference/reportguide/changeinnav_fq.htm)

## Export caveats

- Activity Flex documents Order Reference availability for single-day queries. Collect daily files and combine like schemas, or join through a unique broker order ID using a separate order log. Keep separate executions even if their price and size coincide. Resolve broker busts and corrections first. [IBKR Activity Flex Trades](https://www.ibkrguides.com/reportingreference/reportguide/tradesfq.htm)
- Some TWS layouts omit execution ID, multiplier, expiry, Order Ref or commission. Export the execution ID, add an authoritative multiplier lookup when needed, and use Flex when the TWS export cannot establish execution identity. Missing commission leaves the affected net P&L unknown. A blank Order Ref can be assigned only by a unique ID match. [IBKR TWS Trade Log](https://www.ibkrguides.com/traderworkstation/trade-log.htm)
- An executions export covers fills. Export the order-status history separately for rejected, cancelled and inactive orders. Reason text, order placement time, and an exchange acknowledgement may be unavailable. Use a header-only orders file for periods with no order-status evidence. A zero-fill deviation then signals missing execution evidence.
- Offset-aware timestamps map directly to UTC. Use `--source-timezone` for naive timestamps. `--trade-timezone` bucketing uses the local calendar date. For a venue where an overnight session has a different trading label, prepare aligned source dates or reconcile that session separately before interpreting timing and daily NAV differences.
