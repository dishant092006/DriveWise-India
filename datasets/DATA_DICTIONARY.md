# Dataset field dictionary

## Public source: `raw\variantwise_catalogue.csv`

Snapshot: 2026-09-30, India (`IN`), INR. Prices use `lakh` units and are ex-showroom Delhi prices.

| Field | Meaning |
| --- | --- |
| `market` | Market code; `IN` for India. |
| `currency` | Price currency; `INR`. |
| `priceStyle` | Source price unit; `lakh` means INR 100,000. |
| `priceBasis` | Source price basis; `ex-showroom Delhi`. |
| `brand`, `model` | Manufacturer and model names. |
| `modelId` | Stable source model identifier. |
| `bodyStyle` | Source body-style category. |
| `seats` | Seating capacity. |
| `trim`, `trimId` | Trim name and source trim identifier. |
| `variantId` | Variant identifier, unique only within `modelId`. |
| `variant` | Variant display name. |
| `engine`, `engineId` | Source engine description and source identifier. |
| `fuel` | Source fuel category. |
| `transmission` | Source gearbox/variant label, such as `6MT` or `9AT`. |
| `gearbox` | Normalized source category: `manual` or `automatic`. |
| `price` | Ex-showroom price in INR lakh. |

## Processed public catalogue: `processed\car_catalogue.csv`

All raw source fields above are retained. The loader adds:

| Field | Meaning |
| --- | --- |
| `source_key` | Composite `modelId:variantId` key. |
| `fuel_type` | App-normalized fuel value; plug-in hybrid maps to `Hybrid`, while the original `fuel` remains available. |
| `transmission_type` | App-normalized gearbox value: `Manual` or `Automatic`. |
| `price_inr` | `price` converted from INR lakh to whole INR. |
| `manufacturing_year` | Blank; no model-year value is present in the source. |
| `engine_capacity_cc` | Blank; engine descriptions are not parsed into a guessed displacement. |
| `mileage_kmpl` | Blank; not supplied in this source file. |
| `max_power_ps` | Blank; not supplied in this source file. |
| `max_torque_nm` | Blank; not supplied in this source file. |
| `source_name` | `VariantWise Open Dataset`. |
| `source_data_as_of` | Source snapshot date, `2026-09-30`. |
| `data_source` | `public`. |

## Synthetic records

| File | Fields |
| --- | --- |
| `../tests/fixtures/customers.csv` | `customer_key`, fictional `name`, Indian `city`, `data_source`. |
| `../tests/fixtures/sales.csv` | `transaction_key`, `source_car_key`, `customer_key`, `sale_date`, `quantity`, `unit_price_inr`, `discount_inr`, `tax_inr`, `total_amount_inr`, `payment_method`, `payment_status`, `status`, `data_source`. |
| `../tests/fixtures/feedback.csv` | `feedback_key`, `source_car_key`, `customer_key`, `rating`, template-generated `review_text`, `review_date`, `data_source`. |

All synthetic records use fictional customer identifiers and `data_source=synthetic`. `total_amount_inr` is quantity times unit price, less discount, plus tax. Generated tax is zero and should not be interpreted as a tax rule.
