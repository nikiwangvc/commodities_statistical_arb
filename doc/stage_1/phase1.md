To implement **Phase 1: Universe Selection** using Yahoo Finance, you must navigate the limitations of "Raw" data to build a valid "Adjusted" series. Yahoo Finance does not provide pre-stitched continuous contracts, so your first task is to manage the contract rolls manually to avoid "fake" price jumps.

Here is the detailed, step-by-step developer workflow for Phase 1.

---

### Step 1: Data Acquisition (The Scraper)
Since you are using Yahoo Finance, you must identify the specific tickers for the front-month and back-month contracts. 

* **Ticker Convention:** Commodity futures on Yahoo usually follow the format `[Symbol][Month Code][Year]=F`. (e.g., Corn March 2024 is `CH24=F`).
* **The List:** Build a dictionary of the most liquid commodity pairs mentioned in the BlackBird BAS document (Grains, Softs, Energies).
* **Code Implementation:** Use the `yfinance` library to download the last 2 years of daily data for the current front-month and the next sequential contract.

### Step 2: The "Panama" Adjustment (Continuous Series Generation)
This is the most critical technical step. If you simply join two contracts, the price difference at the expiry date will create a "gap" that ruins the **Johansen Test**.

1.  **Identify the Roll Date:** Standard practice is to roll when the volume or open interest of the second contract ($F_2$) exceeds the first ($F_1$).
2.  **Calculate the Basis Gap:** At the roll date, find the price difference: $Gap = Price_{F2} - Price_{F1}$.
3.  **Back-Adjust:** Subtract this gap from all historical prices of $F_1$. This ensures the "Return" is consistent across the transition.



### Step 3: Pre-Processing (Stationarity Check)
Before running the Johansen Test, you must ensure the individual price series are **Integrated of order 1 [I(1)]**.
* **The Test:** Run the **Augmented Dickey-Fuller (ADF) Test** on each individual asset.
* **The Goal:** The raw prices should *not* be stationary (p-value > 0.05), but their first differences (returns) *should* be stationary (p-value < 0.05). If an asset is already stationary, it doesn't fit the cointegration model.

### Step 4: Core Math (The Johansen Test)
Now you execute the multi-variate test to see if a linear combination of these assets is stationary.

* **Logic:** Unlike the Engle-Granger test (which is for pairs), the Johansen test allows you to test "Baskets" (e.g., Soybean vs. Soybean Oil vs. Soybean Meal).
* **Implementation:** Use the `statsmodels.tsa.vector_ar.vecm` library in Python.
* **The Trace Statistic:** $$\lambda_{trace}(r) = -T \sum_{i=r+1}^{n} \ln(1-\hat{\lambda}_i)$$
* **Decision Rule:** Compare the Trace Statistic against the **99% Critical Value**. If the statistic is higher than the critical value, you have found a cointegrated relationship ($r > 0$).

### Step 5: Output Generation (The Tradable Universe Matrix)
Your code should output a table or matrix that serves as the "Menu" for the rest of your system.

**Required Fields in Matrix:**
| Pair/Basket | Johansen Trace Stat | Critical Value (99%) | P-Value | Cointegrating Vector ($\beta$) |
| :--- | :--- | :--- | :--- | :--- |
| Corn ZC1 vs ZC2 | 18.45 | 15.49 | 0.008 | [1.0, -0.92] |
| Soy Crush (S/SM/BO) | 42.10 | 35.01 | 0.003 | [1.0, -0.5, -0.4] |

---

### Summary Checklist for Phase 1 (Yahoo Finance Specific)

1.  **Lookback:** Ensure you have exactly **730 days** of daily data.
2.  **Volume Filter:** Commodity futures on Yahoo can be thin; discard any pair where the average daily volume is below 5,000 contracts to ensure the "spread" is tradable.
3.  **Frequency:** Stick to **Daily OHLC** for this stage. Hourly data on Yahoo for commodities is often fragmented and missing bars, which will cause the Johansen math to fail.
4.  **Beta Calculation:** The Johansen test will provide you with the **Eigenvector**. This is your $\beta$ for Phase 2. Store this value; it tells you exactly how many units of Asset B to sell for every 1 unit of Asset A you buy.
