# Souly Phase 1B — deterministic sales acceptance dataset

- File: `sales_orders_phase1b.csv` (same folder as this document)
- Rows: **120** data rows + 1 header row
- Columns: `order_id`, `order_date`, `region`, `product`, `channel`, `units`, `unit_price`, `revenue`, `cost`, `order_status`
- Generation: deterministic SplitMix64, seed 20261124 (first seed whose top group totals are all distinct); regenerate with `build_phase1b_dataset.py`

## Data rules

- **Cancelled orders stay in the file** (18 of 120) so cancellation counts are answerable. Their `revenue` and `cost` are `0.00`, so `SUM(revenue)` is already net of cancellations — no filter is required for revenue.
- `units` is *ordered* units. “Units sold” must filter `order_status = 'completed'`.
- Money is stored to 2 dp (whole cents), so sums are exact.
- Derived values are rounded half-up to 2 dp.

## Ten acceptance questions and expected answers

### Q1. What is the total revenue?

- **Expected**: `80650.00`
- SQL equivalent: `SELECT SUM(revenue) FROM <table>`

### Q2. How many orders are in this dataset?

- **Expected**: `120`
- SQL equivalent: `SELECT COUNT(*) FROM <table>`

### Q3. How many orders were cancelled, and what percentage of all orders is that?

- **cancelled_orders**: `18`
- **cancellation_rate_pct**: `15.00`
- SQL equivalent: `SELECT COUNT(*) FILTER (WHERE order_status='cancelled'), 100.0*COUNT(*) FILTER (WHERE order_status='cancelled')/COUNT(*) FROM <table>`

### Q4. What is the total revenue by region?

- **East**: `20850.00`
- **North**: `23375.00`
- **South**: `18355.00`
- **West**: `18070.00`
- top_region: name = North, revenue = 23375.00
- SQL equivalent: `SELECT region, SUM(revenue) FROM <table> GROUP BY region`

### Q5. Which product generated the most revenue, and how much?

- **name**: `Vertex Monitor`
- **revenue**: `38150.00`
- revenue_by_product: Aurora Desk Lamp = 7640.00, Nimbus Chair = 27255.00, Orbit Keyboard = 7605.00, Vertex Monitor = 38150.00
- SQL equivalent: `SELECT product, SUM(revenue) AS r FROM <table> GROUP BY product ORDER BY r DESC LIMIT 1`

### Q6. What is the average order value for completed orders?

- **Expected**: `790.69`
- completed_orders: `102`
- note: `Dividing by all 120 orders instead of 102 completed orders would give 672.08 — that is the wrong answer.`
- SQL equivalent: `SELECT AVG(revenue) FROM <table> WHERE order_status='completed'`

### Q7. Which month in 2025 had the highest revenue, and how much was it?

- **month**: `2025-09`
- **revenue**: `9955.00`
- revenue_by_month: 2025-01 = 3935.00, 2025-02 = 7755.00, 2025-03 = 9225.00, 2025-04 = 7580.00, 2025-05 = 5040.00, 2025-06 = 7190.00, 2025-07 = 6690.00, 2025-08 = 5025.00, 2025-09 = 9955.00, 2025-10 = 6540.00, 2025-11 = 4130.00, 2025-12 = 7585.00
- SQL equivalent: `SELECT date_trunc('month', order_date) AS m, SUM(revenue) AS r FROM <table> GROUP BY m ORDER BY r DESC LIMIT 1`

### Q8. What is the total profit (revenue minus cost) and the profit margin as a percentage?

- **total_profit**: `30063.75`
- **profit_margin_pct**: `37.28`
- total_cost: `50586.25`
- SQL equivalent: `SELECT SUM(revenue)-SUM(cost) AS profit, 100.0*(SUM(revenue)-SUM(cost))/SUM(revenue) AS margin FROM <table>`

### Q9. What is the total revenue by sales channel?

- **Online**: `28110.00`
- **Partner**: `29510.00`
- **Retail**: `23030.00`
- top_channel: name = Partner, revenue = 29510.00
- SQL equivalent: `SELECT channel, SUM(revenue) FROM <table> GROUP BY channel`

### Q10. How many units were sold in completed orders?

- **Expected**: `443`
- units_all_orders: `537`
- note: `Summing units across all 120 orders counts cancelled units too.`
- SQL equivalent: `SELECT SUM(units) FROM <table> WHERE order_status='completed'`

## Summary values

- Total revenue: **80650.00**
- Total cost: **50586.25**
- Total profit: **30063.75** (margin 37.28%)
- Completed orders: **102**
- Cancelled orders: **18** (15.00%)
- AOV (completed): **790.69**
- Units sold (completed): **443**
