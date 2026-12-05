# Dataset validation report

Validation performed against the pinned VariantWise catalogue snapshot and generated demo CSVs.

## Public catalogue

- Source file: `raw\variantwise_catalogue.csv`
- Snapshot: 2026-09-30; pinned source commit: `22182749e83bb765f30dc7c756cbfca236459749`
- Licence: CC BY 4.0; attribution recorded in [README.md](./README.md).
- Rows: 1,167; distinct brands: 17; distinct models: 130.
- Source columns: 19, all present; missing cells: 0.
- Duplicate full rows: 0; duplicate composite `modelId` + `variantId` keys: 0.
- All source rows declare the Indian market, INR, INR-lakh prices, and Delhi ex-showroom basis.
- Price range after conversion: ₹350,000–₹22,493,000.
- Raw SHA-256: `39fe4eac4011dedcdc5a5ccb1c445462ef055f6a415104167ffecd09b8b31036`.

The source's `variantId` is not globally unique by itself, so processing uses the `(modelId, variantId)` pair. Model year, mileage, normalized engine capacity, power, and torque are unavailable in this CSV and intentionally remain missing in the processed file.

## Synthetic datasets

- Customers: 80 fictional placeholder records.
- Sales: 897 generated transactions, dated 2023-01-02 through 2025-12-31; 13 are marked cancelled.
- Feedback: 360 template-generated reviews.
- Every customer, sale, and feedback row has `data_source=synthetic`.
- Missing cells in generated sales: 0.
- All generated car keys resolve to a processed catalogue variant; all ratings are in the 1–5 range and review texts are nonblank.
- All generated sale totals equal quantity × unit price − discount + tax; no total is negative.
- No customer phone numbers or email addresses are generated.

Synthetic transactions and reviews are not observations of the Indian market. Any model trained on them is suitable only to demonstrate the forecasting pipeline; its metrics and forecasts must be labelled synthetic and must not be presented as dealership or market performance.
