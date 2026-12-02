# Power BI report

A Power BI report for managers, built on the dbt marts. File: `shelfcast_sales_report.pbix`.

To open it, use Power BI Desktop (Windows). The saved data opens straight away. To refresh from your own database, go to Transform data, Edit parameters, set `Server` and `Database`, then Refresh.

## Sales overview

How big is the business, is it better than last year, did it really grow, and when do people shop?

![Sales overview](../docs/images/powerbi_sales_overview.png)

## Stores

Which cities and stores sell most per day open, and which product families sell most. Hover over a city on the map to see its key numbers.

![Stores page with map tooltip](../docs/images/powerbi_stores_tooltip.png)

## Store detail

One store only. Right-click a store on the Stores page and choose Drill through.

![Store detail](../docs/images/powerbi_store_detail.png)

## Row-level security

A role filters the stores by city. Viewing as a Quito manager, every page shows only Quito's 18 stores.

![Row-level security, overview](../docs/images/powerbi_rls_quito_overview.png)

![Row-level security, stores](../docs/images/powerbi_rls_quito_stores.png)

## Model

A star schema: two dimensions (date, store) and one fact table (`fct_sales_daily_store_family`, 2.06M rows), in Import mode. All DAX measures are in one table.

![Power BI model](../docs/images/powerbi_model.png)

| Measure | What it means |
|---|---|
| Total units | Units sold |
| Sales per item | Units one product sells in one store on a day it sells |
| Units per day | Units sold per day with sales |
| Items per day | Products with a sale per day, counted in each store |
| Store count | Stores with sales |
| Promotion share | Share of products on promotion (from April 2014, when promotions were recorded) |
| ... vs last year | Change against the same dates one year earlier (only when one year is selected) |

Total units and the row count match the dbt reconciliation test.
