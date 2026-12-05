"use strict";

const main = document.querySelector("#main");
const announcement = document.querySelector("#announcement");
const crumb = document.querySelector("#crumb-page");
const sidebar = document.querySelector("#sidebar");
const menuButton = document.querySelector("#menu");
const dialog = document.querySelector("#api-dialog");
const pageLabels = {
  dashboard: "Dashboard",
  catalogue: "Car catalogue",
  inventory: "Inventory",
  sales: "Sales",
  customers: "Customers",
  accounts: "Admin accounts",
  activity: "Admin activity",
  feedback: "Customer feedback",
  reports: "Reports",
  predictions: "Predictions"
};
const iconPaths = {
  dashboard: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  car: '<path d="m5 11 1.5-4A2 2 0 0 1 8.4 5.7h7.2a2 2 0 0 1 1.9 1.3l1.5 4"/><path d="M3.5 11.5h17v6h-17zM6 17.5v2m12-2v2M6 14.5h.01M18 14.5h.01"/>',
  inventory: '<path d="M4 7.5 12 3l8 4.5-8 4.5-8-4.5Z"/><path d="M4 12l8 4.5 8-4.5M4 16.5l8 4.5 8-4.5M12 12v9"/>',
  receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 8h6m-6 4h6"/>',
  feedback: '<path d="M4 5h16v12H9l-5 4V5Z"/><path d="m12 8 .8 1.7 1.9.3-1.4 1.4.3 2-1.6-.9-1.7.9.3-2-1.4-1.4 1.9-.3L12 8Z"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  report: '<path d="M5 3h10l4 4v14H5z"/><path d="M14 3v5h5M8 12h8m-8 4h8"/>',
  trend: '<path d="m4 16 5-5 4 3 7-8"/><path d="M14 6h6v6"/>',
  star: '<path d="m12 3 2.7 5.5 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9L12 3Z"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
  arrow: '<path d="M19 12H5m7 7-7-7 7-7"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>'
};
let renderSequence = 0;
let announcementTimer;
let chartMetric = "revenue";
const offsets = {};
const filters = {};

function icon(name, extraClass) {
  const contents = iconPaths[name] || iconPaths.info;
  return `<svg class="icon ${extraClass || ""}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${contents}</svg>`;
}

function escapeHTML(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[character]);
}

function formatNumber(value, maximumFractionDigits) {
  return new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: maximumFractionDigits == null ? 0 : maximumFractionDigits
  }).format(Number(value) || 0);
}

function money(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 0, maximumFractionDigits: 2
  }).format(Number(value) || 0);
}

function carTitle(car) {
  return [car.brand, car.model, car.variant].filter(Boolean).join(" ");
}

function carLink(car, text) {
  const carId = car.car_id == null ? car.id : car.car_id;
  return `<a class="model-link" href="#car/${encodeURIComponent(carId)}">${escapeHTML(text || carTitle(car))}</a>`;
}

function sourceBadge(source) {
  const label = source || "unknown";
  return `<span class="tag">${escapeHTML(label)}</span>`;
}

function announce(message) {
  announcement.textContent = message;
  window.clearTimeout(announcementTimer);
  announcementTimer = window.setTimeout(() => {
    announcement.textContent = "";
  }, 4200);
}

async function api(path, options) {
  const config = options || {};
  const headers = config.body
    ? { "Content-Type": "application/json" }
    : {};
  const response = await fetch(path, {
    method: config.method || "GET",
    headers: headers,
    body: config.body
  });
  let result;
  try {
    result = await response.json();
  } catch (error) {
    throw new Error(`The server returned an unreadable response (${response.status}).`);
  }
  if (!response.ok) {
    throw new Error(result.error || `Request failed (${response.status}).`);
  }
  return result;
}

async function allPages(path) {
  const items = [];
  let offset = 0;
  let hasMore = true;
  while (hasMore) {
    const separator = path.includes("?") ? "&" : "?";
    const page = await api(`${path}${separator}limit=200&offset=${offset}`);
    items.push(...page.items);
    offset += page.pagination.limit;
    hasMore = page.pagination.has_more;
  }
  return items;
}

function pageHead(title, subtitle, actions) {
  return `<div class="page-head"><div><div class="eyebrow">DriveWise India / Workspace</div><h1>${escapeHTML(title)}</h1><p class="sub">${escapeHTML(subtitle)}</p></div><div class="actions">${actions || ""}</div></div>`;
}

function sourceNote(text) {
  return `<div class="source-note">${icon("info")}<span>${escapeHTML(text)}</span></div>`;
}

function metricCard(label, value, note, iconName) {
  return `<article class="metric"><div class="metric-top"><span>${escapeHTML(label)}</span><span class="icon-box">${icon(iconName)}</span></div><div class="value">${escapeHTML(value)}</div><small>${escapeHTML(note)}</small></article>`;
}

function emptyState(message) {
  return `<div class="empty-state">${escapeHTML(message)}</div>`;
}

function statusBadge(value) {
  const styles = {
    "Completed": "good",
    "Paid": "good",
    "In stock": "good",
    "Positive": "good",
    "Pending": "warn",
    "Partial": "warn",
    "Low stock": "warn",
    "Neutral": "warn",
    "Cancelled": "bad",
    "Negative": "bad",
    "Out of stock": "bad",
    "Not recorded": ""
  };
  const label = value || "Not recorded";
  return `<span class="status ${styles[label] || ""}">${escapeHTML(label)}</span>`;
}

function salesTable(rows) {
  if (!rows.length) return emptyState("No matching sales were found.");
  return `<div class="table-wrap"><table><thead><tr><th>Sale ID</th><th>Date</th><th>Car</th><th>Customer</th><th class="number">Qty</th><th class="number">Total</th><th>Sale status</th><th>Payment</th><th>Source</th></tr></thead><tbody>${rows.map((sale) => `<tr><td>${escapeHTML(sale.sale_code)}</td><td>${escapeHTML(sale.sale_date)}</td><td>${carLink(sale, `${sale.model} ${sale.variant}`)}</td><td>${escapeHTML(sale.customer_name)}</td><td class="number">${formatNumber(sale.quantity)}</td><td class="number">${money(sale.total_amount)}</td><td>${statusBadge(sale.status)} ${sale.status === "Completed" && sale.data_source === "manual" && sale.payment_status === "Pending" ? `<button class="button" data-action="cancel-sale" data-sale-id="${sale.id}">Cancel</button>` : ""}</td><td>${statusBadge(sale.payment_status)} ${sale.status === "Completed" && sale.data_source === "manual" && sale.payment_status !== "Paid" ? `<button class="button" data-action="edit-payment" data-payment-kind="sale" data-record-id="${sale.id}" data-payment-status="${escapeHTML(sale.payment_status)}">Update</button>` : ""}</td><td>${sourceBadge(sale.data_source)}</td></tr>`).join("")}</tbody></table></div>`;
}

function pager(route, pagination) {
  if (!pagination || pagination.total <= pagination.limit) return "";
  const currentOffset = pagination.offset;
  const previousOffset = Math.max(0, currentOffset - pagination.limit);
  const nextOffset = currentOffset + pagination.limit;
  return `<div class="toolbar"><span class="muted">Showing ${formatNumber(currentOffset + 1)}–${formatNumber(Math.min(currentOffset + pagination.limit, pagination.total))} of ${formatNumber(pagination.total)}</span><button class="button" data-action="page" data-route="${escapeHTML(route)}" data-offset="${previousOffset}" ${currentOffset === 0 ? "disabled" : ""}>Previous</button><button class="button" data-action="page" data-route="${escapeHTML(route)}" data-offset="${nextOffset}" ${!pagination.has_more ? "disabled" : ""}>Next</button></div>`;
}

function searchForm(route, placeholder, extraFields) {
  const values = filters[route] || {};
  return `<form class="catalogue-tools" data-search-form="${escapeHTML(route)}"><input type="search" name="q" value="${escapeHTML(values.q || "")}" placeholder="${escapeHTML(placeholder)}" aria-label="${escapeHTML(placeholder)}">${extraFields || ""}<button class="button" type="submit">${icon("search")} Search</button></form>`;
}

function chartSvg(rows) {
  if (!rows.length) return emptyState("There are no completed monthly sales to chart.");
  const values = rows.map((row) => chartMetric === "units" ? Number(row.units) : Number(row.revenue_inr));
  const maximum = Math.max(...values, 1) * 1.12;
  const points = values.map((value, index) => {
    const x = 48 + index * 628 / Math.max(1, values.length - 1);
    const y = 172 - value / maximum * 128;
    return `${index === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).join(" ");
  const circles = values.map((value, index) => {
    const x = 48 + index * 628 / Math.max(1, values.length - 1);
    const y = 172 - value / maximum * 128;
    const title = chartMetric === "units" ? `${formatNumber(value)} units` : money(value);
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.5" fill="#0b9b88"><title>${escapeHTML(rows[index].month)}: ${escapeHTML(title)}</title></circle>`;
  }).join("");
  const labels = rows.map((row, index) => {
    if (index % 2 !== 0 && index !== rows.length - 1) return "";
    const x = 48 + index * 628 / Math.max(1, values.length - 1);
    return `<text x="${x.toFixed(1)}" y="202" text-anchor="middle">${escapeHTML(row.month.slice(2))}</text>`;
  }).join("");
  const grid = [48, 88, 128, 172].map((y) => `<path d="M48 ${y}H676" stroke="#e9edf2" stroke-width="1"/>`).join("");
  return `<svg viewBox="0 0 720 218" role="img" aria-label="Monthly ${chartMetric === "units" ? "completed sales units" : "completed sales revenue"}">${grid}<path d="${points}" fill="none" stroke="#0b9b88" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>${circles}${labels}</svg>`;
}

function donutSvg(rows) {
  const total = rows.reduce((n, row) => n + Number(row.variants || 0), 0) || 1;
  const colors = ["#0b9b88", "#4378d1", "#f2a23a", "#9a75d1", "#df6680", "#7c8998"];
  let start = 0;
  const segments = rows.map((row, i) => {
    const end = start + Number(row.variants || 0) / total * 100;
    const part = `${colors[i % colors.length]} ${start}% ${end}%`;
    start = end;
    return `<span><i style="background:${colors[i % colors.length]}"></i>${escapeHTML(row.fuel_type)} <b>${formatNumber(row.variants)}</b></span>`;
  }).join("");
  return `<article class="panel panel-pad"><h2>Vehicle mix</h2><div class="donut-row"><div class="donut" style="--donut:conic-gradient(${rows.map((row,i)=>colors[i%colors.length]+" "+rows.slice(0,i).reduce((n,x)=>n+Number(x.variants),0)/total*100+"% "+rows.slice(0,i+1).reduce((n,x)=>n+Number(x.variants),0)/total*100+"%").join(",")})"><b>${formatNumber(total)}</b><small>cars</small></div><div class="donut-legend">${segments}</div></div></article>`;
}

function metricButton(label, mode) {
  return `<button class="tab" data-action="chart-mode" data-mode="${mode}" aria-pressed="${chartMetric === mode}">${label}</button>`;
}

function ranking(rows) {
  if (!rows.length) return emptyState("No completed sales are available for model rankings.");
  const max = Math.max(...rows.map((row) => Number(row.units)), 1);
  return `<div class="ranking">${rows.map((row) => `<div class="rank"><div class="rank-line"><span>${escapeHTML(`${row.brand} ${row.model} ${row.variant}`)}</span><span>${formatNumber(row.units)} units ${sourceBadge(row.data_source)}</span></div><div class="track"><i style="width:${Math.max(3, Number(row.units) / max * 100)}%"></i></div></div>`).join("")}</div>`;
}

function dashboardQuickActions() {
  return `<article class="panel"><div class="panel-head"><div><h2>Quick actions</h2><p>Shortcuts to database-backed workflows</p></div></div><div class="quick-actions">
    <button class="quick-action" data-action="new-sale">${icon("receipt")}<span>Record sale</span></button>
    <a class="quick-action" href="#inventory">${icon("inventory")}<span>Update inventory</span></a>
    <button class="quick-action" data-action="new-customer">${icon("feedback")}<span>Add customer</span></button>
    <a class="quick-action" href="#reports">${icon("report")}<span>View reports</span></a>
  </div></article>`;
}

async function dashboardPage() {
  const results = await Promise.all([
    api("/api/dashboard"),
    api("/api/reports/monthly-sales?months=12"),
    api("/api/reports/sales-by-car?limit=5"),
    api("/api/sales?limit=5"),
    api("/api/feedback/analysis"), api("/api/catalogue-summary")
  ]);
  const dashboard = results[0];
  const monthly = results[1].items;
  const topCars = results[2].items;
  const recentSales = results[3].items;
  const featuredCars = results[5].featured.filter((car) => car.image_url).slice(0, 7);
  const reviewNote = dashboard.feedback.average_rating == null
    ? "No feedback ratings recorded"
    : `${dashboard.feedback.average_rating.toFixed(1)} / 5 recorded average`;
  const actions = `<a class="button" href="#reports">View reports</a>`;
  const monthlyTable = monthly.length
    ? `<div class="table-wrap"><table><thead><tr><th>Month</th><th class="number">Orders</th><th class="number">Units</th><th class="number">Revenue</th></tr></thead><tbody>${monthly.map((item) => `<tr><td>${escapeHTML(item.month)}</td><td class="number">${formatNumber(item.orders)}</td><td class="number">${formatNumber(item.units)}</td><td class="number">${money(item.revenue_inr)}</td></tr>`).join("")}</tbody></table></div>`
    : emptyState("No completed monthly sales are available.");
  return `${pageHead("Dashboard", "Live dealership overview", actions)}
    <section class="metrics admin-kpis">
      ${metricCard("Inventory health", formatNumber(dashboard.inventory.available_units), `${formatNumber(dashboard.catalogue.cars)} listed vehicles`, "inventory")}
      ${metricCard("Monthly revenue", monthly.length ? money(monthly.at(-1).revenue_inr) : "?", "Latest recorded month", "trend")}
      ${metricCard("Active audience", formatNumber(dashboard.customers?.customers || 0), "Registered customers", "feedback")}
      ${metricCard("Operations queue", formatNumber(dashboard.inventory.low_stock_cars), "Low stock vehicles", "receipt")}
    </section>
    <section class="admin-middle">
      <article class="panel"><div class="panel-head"><div><h2>Sales report</h2><p>Monthly recorded sales ? INR</p></div><div class="tabs" role="group" aria-label="Chart metric">${metricButton("Units", "units")}${metricButton("Revenue", "revenue")}</div></div><div class="plot">${chartSvg(monthly)}</div></article>
      <article class="panel"><div class="panel-head"><h2>Quick actions</h2></div><div class="quick-grid"><button class="quick-action" data-action="new-sale">${icon("receipt")}Record sale</button><a class="quick-action" href="#inventory">${icon("inventory")}Inventory</a><a class="quick-action" href="#catalogue">${icon("car")}Vehicle list</a><a class="quick-action" href="#feedback">${icon("feedback")}Reviews</a></div></article>
      ${donutSvg(results[5].fuels)}
    </section>
    <section class="panel listing-panel"><div class="panel-head"><div><h2>Featured vehicles</h2><p>${formatNumber(dashboard.catalogue.cars)} catalogue records · photo-ready models shown here</p></div><a class="button" href="#catalogue">View all</a></div><div class="table-wrap"><table><thead><tr><th>Photo</th><th>Vehicle</th><th>Year</th><th>Fuel</th><th class="number">Price</th><th>Stock status</th><th>Source</th></tr></thead><tbody>${featuredCars.map(car=>`<tr><td>${photoMarkup(car,true)}</td><td>${carLink(car, carTitle(car))}</td><td>${car.manufacturing_year || "—"}</td><td>${escapeHTML(car.fuel_type)}</td><td class="number">${money(car.price)}</td><td>${statusBadge(car.inventory_status || "Not recorded")}</td><td>${sourceBadge(car.data_source)}</td></tr>`).join("") || `<tr><td colspan="7">Add photos to feature vehicles here.</td></tr>`}</tbody></table></div></section>`;
}

function fuelOptions(selected) {
  const options = ["Petrol", "Diesel", "Hybrid", "Electric", "CNG", "Other"];
  return options.map((fuel) => `<option value="${fuel}" ${selected === fuel ? "selected" : ""}>${fuel}</option>`).join("");
}

async function cataloguePage(route) {
  const limit = 100;
  const offset = offsets[route] || 0;
  const query = filters[route] || {};
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (query.q) params.set("q", query.q);
  if (query.fuel) params.set("fuel", query.fuel);
  const page = await api(`/api/cars?${params.toString()}`);
  const rows = page.items.map((car) => `<tr><td><div class="car-name"><a href="#car/${car.id}" aria-label="View ${escapeHTML(carTitle(car))}">${photoMarkup(car,true)}</a><span><strong>${carLink(car, `${car.brand} ${car.model}`)}</strong><small>${escapeHTML(car.variant)} · ${car.manufacturing_year || "Year not recorded"}</small></span></div></td><td>${escapeHTML(car.fuel_type)}</td><td>${escapeHTML(car.transmission)}</td><td class="number">${money(car.price)}${car.auto_priced ? " ? estimate" : ""}</td><td class="number">${car.quantity_available == null ? "—" : formatNumber(car.quantity_available)}</td><td>${statusBadge(car.inventory_status)}</td><td>${sourceBadge(car.data_source)}</td></tr>`).join("");
  return `${pageHead("Car catalogue", `${formatNumber(page.pagination.total)} matching variants from the database.`, adminMode() ? `<button class="button primary" data-action="new-car">${icon("plus")} Add car</button>` : "")}
    <section class="panel">${searchForm(route, "Search brand, model or variant", `<select name="fuel" aria-label="Filter by fuel"><option value="">All fuel types</option>${fuelOptions(query.fuel)}</select>`)}<div class="table-wrap"><table><thead><tr><th>Car</th><th>Fuel</th><th>Transmission</th><th class="number">Catalogue price</th><th class="number">Stock</th><th>Stock status</th><th>Source</th></tr></thead><tbody>${rows || `<tr><td colspan="7">No matching cars found.</td></tr>`}</tbody></table></div>${pager(route, page.pagination)}</section>`;
}

async function inventoryPage(route) {
  const limit = 100;
  const offset = offsets[route] || 0;
  const page = await api(`/api/inventory?limit=${limit}&offset=${offset}`);
  const rows = page.items.map((item) => `<tr><td>${carLink(item, carTitle(item))}</td><td class="number">${item.quantity_available == null ? "—" : formatNumber(item.quantity_available)}</td><td class="number">${item.reorder_level == null ? "—" : formatNumber(item.reorder_level)}</td><td class="number">${money(item.price)}</td><td>${statusBadge(item.status)}</td><td>${sourceBadge(item.data_source)}</td><td><button class="button" data-action="restock" data-car-id="${item.car_id}" data-car-title="${escapeHTML(carTitle(item))}">Record stock</button></td></tr>`).join("");
  return `${sourceNote("A blank stock level means inventory is not recorded. Catalogue prices are not stock valuations.")}${pageHead("Inventory", "Record stock explicitly; no initial stock was inferred from catalogue data.", "")}
    <section class="panel"><div class="panel-head"><div><h2>Inventory by variant</h2><p>${formatNumber(page.pagination.total)} catalogue variants</p></div></div><div class="table-wrap"><table><thead><tr><th>Car</th><th class="number">Available</th><th class="number">Reorder level</th><th class="number">Catalogue price</th><th>Status</th><th>Source</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table></div>${pager(route, page.pagination)}</section>`;
}

async function salesPage(route) {
  const limit = 100;
  const offset = offsets[route] || 0;
  const query = filters[route] || {};
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  ["q", "status", "payment_status", "date_from", "date_to"].forEach((key) => {
    if (query[key]) params.set(key, query[key]);
  });
  const page = await api(`/api/sales?${params.toString()}`);
  const bookings = adminMode() ? (await api("/api/bookings")).items : [];
  const bookingRows = bookings.map((booking) => `<tr><td>B-${String(booking.id).padStart(6,"0")}</td><td>${photoMarkup(booking,true)}</td><td>${escapeHTML(booking.requested_at)}</td><td>${carLink(booking, `${booking.brand} ${booking.model} ${booking.variant}`)}</td><td>${escapeHTML(booking.customer_name)}</td><td class="number">${formatNumber(booking.quantity)}</td><td class="number">${money(booking.quantity*booking.unit_price)}</td><td>${statusBadge("Pending")}</td><td>${statusBadge(booking.payment_status || "Pending")} <button class="button" data-action="edit-payment" data-payment-kind="booking" data-record-id="${booking.id}" data-payment-status="${escapeHTML(booking.payment_status || "Pending")}">Update</button></td><td><div class="row-actions"><button class="button primary" data-action="confirm-booking" data-booking-id="${booking.id}">Confirm</button><button class="button" data-action="reject-booking" data-booking-id="${booking.id}">Reject</button></div></td></tr>`).join("");
  const fields = `<select name="status" aria-label="Filter sale status"><option value="">All sale statuses</option><option value="Completed" ${query.status === "Completed" ? "selected" : ""}>Completed</option><option value="Cancelled" ${query.status === "Cancelled" ? "selected" : ""}>Cancelled</option></select><select name="payment_status" aria-label="Filter payment status"><option value="">All payment states</option><option value="Paid" ${query.payment_status === "Paid" ? "selected" : ""}>Paid</option><option value="Pending" ${query.payment_status === "Pending" ? "selected" : ""}>Pending</option><option value="Partial" ${query.payment_status === "Partial" ? "selected" : ""}>Partial</option></select><label class="sr" for="sales-from">From</label><input id="sales-from" name="date_from" type="date" value="${escapeHTML(query.date_from || "")}" aria-label="Sales from date"><label class="sr" for="sales-to">To</label><input name="date_to" type="date" value="${escapeHTML(query.date_to || "")}" aria-label="Sales through date">`;
  return `${pageHead("Sales", "Review customer booking requests and manage completed transactions.", `<button class="button primary" data-action="new-sale">${icon("plus")} Record sale</button>`)}
    ${adminMode() ? `<section class="panel"><div class="panel-head"><div><h2>Booking requests</h2><p>Payment status and booking confirmation are recorded separately. Confirming converts the request into one sale.</p></div><span class="badge">${bookings.length} pending</span></div><div class="table-wrap"><table><thead><tr><th>Request</th><th>Photo</th><th>Requested</th><th>Car</th><th>Customer</th><th class="number">Qty</th><th class="number">Quoted total</th><th>Booking</th><th>Payment</th><th>Action</th></tr></thead><tbody>${bookingRows || `<tr><td colspan="10">No pending booking requests.</td></tr>`}</tbody></table></div></section>` : ""}
    <section class="panel" style="margin-top:1rem">${searchForm(route, "Search sale, car or customer", fields)}${salesTable(page.items)}${pager(route, page.pagination)}</section>`;
}

async function customersPage(route) {
  const limit = 100;
  const offset = offsets[route] || 0;
  const query = (filters[route] || {}).q || "";
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (query) params.set("q", query);
  const page = await api(`/api/customers?${params.toString()}`);
  const rows = page.items.map((customer) => `<tr><td><strong>${escapeHTML(customer.name)}</strong></td><td>${escapeHTML(customer.city || "—")}</td><td class="number">${formatNumber(customer.orders)}</td><td class="number">${money(customer.spend_inr)}</td><td>${escapeHTML(customer.last_purchase || "—")}</td><td>${sourceBadge(customer.data_source)}</td></tr>`).join("");
  return `${pageHead("Customers", "Customer profiles and completed purchase totals.", `<button class="button primary" data-action="new-customer">${icon("plus")} Add customer</button>`)}
    <section class="panel">${searchForm(route, "Search name or city", "")}<div class="table-wrap"><table><thead><tr><th>Customer</th><th>City</th><th class="number">Orders</th><th class="number">Spend</th><th>Last purchase</th><th>Source</th></tr></thead><tbody>${rows || `<tr><td colspan="6">No matching customers found.</td></tr>`}</tbody></table></div>${pager(route, page.pagination)}</section>`;
}

async function adminAccountsPage() {
  const result = await api("/api/admin/accounts");
  const rows = result.items.map((account) => `<tr><td><strong>${escapeHTML(account.name)}</strong>${account.id === viewer?.id ? " <span class=\"tag\">You</span>" : ""}</td><td>${escapeHTML(account.email)}</td><td><span class="status ${account.is_active ? "status-available" : "status-cancelled"}">${account.is_active ? "Active" : "Disabled"}</span></td><td>${account.id === viewer?.id ? "Current account" : `<div class="row-actions"><button class="button" data-action="reset-admin-password" data-account-id="${account.id}" ${account.is_active ? "" : "disabled"}>Reset password</button><button class="button ${account.is_active ? "danger" : "primary"}" data-action="toggle-admin-account" data-account-id="${account.id}" data-is-active="${Boolean(account.is_active)}">${account.is_active ? "Disable" : "Reactivate"}</button></div>`}</td></tr>`).join("");
  return `${pageHead("Admin accounts", "Create administrator logins and manage access for your dealership workspace.", "")}
    <section class="section-grid admin-accounts-grid"><article class="panel panel-pad"><h2>Create an admin account</h2><p class="hint">New admins can manage vehicles, prices, photos, inventory, sales and feedback. Use a unique email and a password with at least 10 characters.</p><form class="api-form admin-create-form" data-api-form="admin-create"><div class="form-grid">${field("name", "Full name", "text", "required maxlength=\"120\" autocomplete=\"name\"")}${field("email", "Email address", "email", "required maxlength=\"254\" autocomplete=\"email\"")}${field("password", "Temporary password", "password", "required minlength=\"10\" maxlength=\"256\" autocomplete=\"new-password\"")}</div><p class="form-error" role="alert" aria-live="polite"></p><button class="button primary" type="submit">Create administrator</button></form></article>
    <article class="panel"><div class="panel-head"><div><h2>Administrators</h2><p>${formatNumber(result.items.length)} accounts with administrator access.</p></div></div><div class="table-wrap"><table><thead><tr><th>Name</th><th>Email</th><th>Status</th><th>Actions</th></tr></thead><tbody>${rows || `<tr><td colspan="4">No administrator accounts found.</td></tr>`}</tbody></table></div></article></section>
    <section class="panel panel-pad admin-data-tools"><div><h2>Car data and backup</h2><p class="hint">Import a CSV of vehicle records, export the catalogue or download a complete SQLite backup.</p></div><div class="actions"><button class="button primary" data-action="import-cars-csv">Import cars CSV</button><a class="button" href="/api/admin/cars/export.csv">Export cars CSV</a><a class="button" href="/api/admin/backup">Download backup</a><a class="button" href="#activity">View admin activity</a></div></section>`;
}

async function adminActivityPage() {
  const log = await api("/api/admin/audit?limit=150");
  const rows = log.items.map((item) => {
    const detail = Object.entries(item.details || {}).map(([key, value]) => `${key.replaceAll("_", " ")}: ${["price", "unit_price", "total_amount"].includes(key) ? money(value) : String(value)}`).join(" · ");
    return `<tr><td>${escapeHTML(item.created_at)}</td><td><strong>${escapeHTML(item.actor_name || "Former account")}</strong><small class="block-muted">${escapeHTML(item.actor_email || "")}</small></td><td>${escapeHTML(item.action.replaceAll("_", " "))}</td><td><code>${escapeHTML(item.path)}</code></td><td>${escapeHTML(detail || "—")}</td><td>${item.status_code}</td></tr>`;
  }).join("");
  return `${pageHead("Admin activity", "Recent successful changes made by administrator accounts.", `<a class="button" href="#accounts">Manage administrators</a>`)}<section class="panel"><div class="panel-head"><div><h2>Audit history</h2><p>Latest ${formatNumber(log.items.length)} of ${formatNumber(log.pagination.total)} recorded actions.</p></div></div><div class="table-wrap"><table><thead><tr><th>Time (UTC)</th><th>Administrator</th><th>Action</th><th>Request</th><th>Change summary</th><th>Result</th></tr></thead><tbody>${rows || `<tr><td colspan="6">No admin changes have been recorded yet.</td></tr>`}</tbody></table></div></section>`;
}

async function feedbackPage(route) {
  const limit = 100;
  const offset = offsets[route] || 0;
  const query = filters[route] || {};
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (query.q) params.set("q", query.q);
  if (query.rating) params.set("rating", query.rating);
  const results = await Promise.all([
    api(`/api/feedback?${params.toString()}`),
    api("/api/feedback/analysis")
  ]);
  const page = results[0];
  const summary = results[1];
  const rows = page.items.map((review) => `<article class="review"><div class="row"><strong>${escapeHTML(review.customer_name || "Customer not linked")}</strong><span>${carLink(review, `${review.model} ${review.variant}`)}</span><span class="rating-stars" aria-label="${review.rating} out of 5">${"★".repeat(review.rating)}${"☆".repeat(5 - review.rating)}</span>${statusBadge(review.sentiment || "Not analyzed")} ${sourceBadge(review.data_source)}</div><p>${escapeHTML(review.review_text || "No written review.")}</p><small>${escapeHTML(review.review_date)}</small></article>`).join("");
  const summaryMarkup = summary.processed_reviews
    ? summary.overall_by_source.map((item) => `<div class="sentiment-row ${item.sentiment.toLowerCase()}"><span>${escapeHTML(item.data_source)} · ${escapeHTML(item.sentiment)}</span><div class="sentiment-track"><i style="width:${Math.min(100, item.reviews / summary.processed_reviews * 100)}%"></i></div><b>${formatNumber(item.reviews)}</b></div>`).join("")
    : emptyState("Reviews have not been analyzed yet.");
  return `${sourceNote(summary.limitation)}${pageHead("Customer feedback", "Ratings, original review text and separately stored analysis.", `<button class="button" data-action="analyze-feedback">${icon("trend")} Analyze pending</button><button class="button" data-action="reanalyze-feedback">Re-analyze all</button><button class="button primary" data-action="new-feedback">${icon("plus")} Add feedback</button>`)}
    <section class="section-grid"><article class="panel panel-pad"><h2>Overall sentiment</h2><p class="hint">${formatNumber(summary.processed_reviews)} of the stored reviews analyzed</p>${summaryMarkup}</article><article class="panel panel-pad"><h2>Attribute analysis</h2><p class="hint">Counts retain the source of each original review.</p>${summary.attributes_by_source.length ? `<div class="table-wrap"><table><thead><tr><th>Source</th><th>Attribute</th><th>Sentiment</th><th class="number">Mentions</th></tr></thead><tbody>${summary.attributes_by_source.map((item) => `<tr><td>${sourceBadge(item.data_source)}</td><td>${escapeHTML(item.attribute)}</td><td>${statusBadge(item.sentiment)}</td><td class="number">${formatNumber(item.mentions)}</td></tr>`).join("")}</tbody></table></div>` : emptyState("Attribute results will appear after analysis.")}</article></section>
    <section class="panel"><div class="panel-head"><div><h2>Reviews</h2><p>Original text is not changed by analysis.</p></div></div>${searchForm(route, "Search review or car", `<select name="rating" aria-label="Filter by rating"><option value="">All ratings</option>${[5, 4, 3, 2, 1].map((rating) => `<option value="${rating}" ${String(query.rating || "") === String(rating) ? "selected" : ""}>${rating} stars</option>`).join("")}</select>`)}${rows || `<div class="panel-pad">No matching reviews found.</div>`}${pager(route, page.pagination)}</section>`;
}

async function reportsPage() {
  const results = await Promise.all([
    api("/api/reports/monthly-sales?months=12"),
    api("/api/reports/sales-by-car?limit=20"),
    api("/api/feedback/analysis"),
    api("/api/dashboard")
  ]);
  const monthly = results[0].items;
  const byCar = results[1].items;
  const sentiment = results[2];
  const inventory = results[3].inventory;
  return `${sourceNote("Completed recorded sales only. Synthetic transactions are shown with their source and are not real business performance.")}${pageHead("Reports", "Aggregate sales, inventory coverage and feedback results.", "")}
    <section class="section-grid"><article class="panel"><div class="panel-head"><div><h2>Monthly sales summary</h2><p>Latest observed months; cancelled sales excluded.</p></div></div>${monthly.length ? `<div class="table-wrap"><table><thead><tr><th>Month</th><th class="number">Orders</th><th class="number">Units</th><th class="number">Revenue</th></tr></thead><tbody>${monthly.map((item) => `<tr><td>${escapeHTML(item.month)}</td><td class="number">${formatNumber(item.orders)}</td><td class="number">${formatNumber(item.units)}</td><td class="number">${money(item.revenue_inr)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="panel-pad">${emptyState("No completed sales.")}</div>`}</article>
    <article class="panel"><div class="panel-head"><div><h2>Top car variants</h2><p>Separated by recorded data source.</p></div></div>${byCar.length ? `<div class="table-wrap"><table><thead><tr><th>Car</th><th>Source</th><th class="number">Units</th><th class="number">Revenue</th></tr></thead><tbody>${byCar.map((item) => `<tr><td>${carLink(item, carTitle(item))}</td><td>${sourceBadge(item.data_source)}</td><td class="number">${formatNumber(item.units)}</td><td class="number">${money(item.revenue_inr)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="panel-pad">${emptyState("No completed sales.")}</div>`}</article></section>
    <section class="section-grid"><article class="panel panel-pad"><h2>Inventory recording coverage</h2><p class="hint">${formatNumber(inventory.recorded_cars)} of ${formatNumber(inventory.recorded_cars + inventory.unrecorded_cars)} cars have an explicitly recorded stock balance.</p>${metricCard("Known available units", formatNumber(inventory.available_units), "Unrecorded quantities remain unknown", "inventory")}</article><article class="panel panel-pad"><h2>Feedback analysis</h2><p class="hint">${formatNumber(sentiment.processed_reviews)} reviews processed with a rule-based heuristic.</p>${sentiment.overall_by_source.length ? sentiment.overall_by_source.map((item) => `<p>${sourceBadge(item.data_source)} ${escapeHTML(item.sentiment)}: ${formatNumber(item.reviews)}</p>`).join("") : emptyState("Analyze feedback to generate sentiment summaries.")}</article></section>`;
}

async function predictionsPage() {
  const {model:metrics} = await api("/api/catalogue-summary");
  const offset = offsets.predictions || 0;
  const page = await api(`/api/predictions?limit=100&offset=${offset}`);
  const items = page.items;
  const rows = items.map((item) => `<tr><td>${escapeHTML(item.target_period)}</td><td>${escapeHTML(item.prediction_type)}</td><td>${escapeHTML(item.model_name)}</td><td class="number">${item.prediction_type === "Revenue" ? money(item.predicted_value) : formatNumber(item.predicted_value, 2)}</td><td class="number">${item.mae == null ? "?" : item.prediction_type === "Revenue" ? money(item.mae) : formatNumber(item.mae, 2)}</td><td class="number">${item.rmse == null ? "?" : item.prediction_type === "Revenue" ? money(item.rmse) : formatNumber(item.rmse, 2)}</td><td>${sourceBadge(item.training_source)}</td></tr>`).join("");
  return `${sourceNote("Forecasts are not actual sales. Synthetic-history forecasts are demonstrations, not reliable market predictions.")}${pageHead("Predictions", "Aggregate monthly forecasts and chronological baseline metrics.", `<button class="button primary" data-action="new-forecast">${icon("trend")} Run forecast</button>`)}
    <section class="panel"><div class="panel-head"><div><h2>Stored forecasts</h2><p>Future values are stored separately from sales; ${formatNumber(page.pagination.total)} prediction rows.</p></div></div>${items.length ? `<div class="table-wrap"><table><thead><tr><th>Target month</th><th>Measure</th><th>Model</th><th class="number">Forecast</th><th class="number">MAE</th><th class="number">RMSE</th><th class="number">R²</th><th>Training source</th></tr></thead><tbody>${items.map((item) => `<tr><td>${escapeHTML(item.target_period)}</td><td>${escapeHTML(item.prediction_type)}</td><td>${escapeHTML(item.model_name)}</td><td class="number">${item.prediction_type === "Revenue" ? money(item.predicted_value) : formatNumber(item.predicted_value, 2)}</td><td class="number">${item.mae == null ? "?" : item.prediction_type === "Revenue" ? money(item.mae) : formatNumber(item.mae, 2)}</td><td class="number">${item.rmse == null ? "?" : item.prediction_type === "Revenue" ? money(item.rmse) : formatNumber(item.rmse, 2)}</td><td class="number">${item.r_squared == null ? "—" : formatNumber(item.r_squared, 3)}</td><td>${sourceBadge(item.training_source)}</td></tr>`).join("")}</tbody></table></div>${pager("predictions", page.pagination)}` : `<div class="panel-pad">${emptyState("No forecast is stored yet. Run one after reviewing the source and history requirements.")}</div>`}</section>
    <section class="panel panel-pad" style="margin-top:1rem"><h2>New-car price estimation</h2><p class="hint">A separate Ridge model estimates Delhi ex-showroom price from brand, model, variant, fuel, gearbox and seats. The final fit uses ${formatNumber(metrics.training_variants)} public variants. On ${formatNumber(metrics.held_out_variants)} variants from held-out model families, mean absolute error was ${money(metrics.unseen_model_mae_inr)}.</p><h2>Sales forecast evaluation</h2><p class="hint">Standardized Ridge regression is compared with a 12-month seasonal-naive baseline. Stored errors use recursive backtests at each forecast horizon. A dash means there were too few holdout months to score that horizon. At least 24 completed months are required.</p><p class="hint">Forecasts are dealership-wide, not per-car estimates. Synthetic data is not representative of the Indian market.</p></section>`;
}

function priceHistoryChart(result, car) {
  const history = result.price_history || [];
  const points = history.length >= 2
    ? history.map((item) => ({ label: item.month, price: Number(item.average_price), note: `${item.transactions} completed sale${item.transactions === 1 ? "" : "s"}` }))
    : (result.comparable_prices || []).map((item) => ({ label: item.variant || item.manufacturing_year || "Variant", price: Number(item.price), note: item.data_source === "public" ? "Public catalogue" : "Dealer listing" }));
  const title = history.length >= 2 ? "Average completed sale price" : "Comparable variant prices";
  if (!points.length) return `<article class="panel panel-pad"><h2>Avg price range</h2>${emptyState("No comparable prices or completed sales are recorded for this model yet.")}</article>`;
  const values = points.map((point) => point.price);
  const minimum = Math.min(...values) * .94;
  const maximum = Math.max(...values) * 1.06;
  const range = maximum - minimum || 1;
  const coords = points.map((point, index) => ({
    x: points.length === 1 ? 360 : 48 + index * 624 / (points.length - 1),
    y: 164 - (point.price - minimum) / range * 112,
    ...point
  }));
  const line = coords.map((point, index) => `${index ? "L" : "M"}${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(" ");
  const dots = coords.map((point) => `<circle cx="${point.x}" cy="${point.y}" r="4" fill="#11b99c"><title>${escapeHTML(point.label)} · ${money(point.price)} · ${escapeHTML(point.note)}</title></circle>`).join("");
  const labels = coords.map((point, index) => index % Math.ceil(coords.length / 6) === 0 || index === coords.length - 1 ? `<text x="${point.x}" y="196" text-anchor="middle">${escapeHTML(point.label.length > 9 ? point.label.slice(0, 8) + "…" : point.label)}</text>` : "").join("");
  const ticks = [0, 1, 2, 3].map((i) => {
    const y = 52 + i * 36;
    const value = maximum - (maximum - minimum) * i / 3;
    return `<path d="M48 ${y}H672" stroke="#e9edf2"/><text x="40" y="${y + 4}" text-anchor="end">${money(value)}</text>`;
  }).join("");
  return `<article class="panel panel-pad"><div class="price-chart-heading"><div><h2>Avg price range</h2><p>${escapeHTML(title)} · INR</p></div><span class="data-pill">${history.length >= 2 ? "Recorded sales" : "Current listings"}</span></div><svg class="price-chart" viewBox="0 0 720 218" role="img" aria-label="${escapeHTML(title)} for ${escapeHTML(car.brand)} ${escapeHTML(car.model)}">${ticks}<path d="${line}" fill="none" stroke="#11b99c" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>${dots}${labels}</svg><p class="chart-note">${history.length >= 2 ? "Based on recorded completed sales for this model." : "Based on matching model listings; prices are not historical."}</p></article>`;
}

async function carDetailsPage(carId) {
  const result = await api(`/api/cars/${encodeURIComponent(carId)}`);
  const car = result.car;
  if (!result.comparable_prices?.length) {
    const search = await api(`/api/cars?limit=200&q=${encodeURIComponent(`${car.brand} ${car.model}`)}`);
    result.comparable_prices = search.items.filter((item) => item.brand === car.brand && item.model === car.model)
      .map(({ id, variant, manufacturing_year, price, data_source }) => ({ id, variant, manufacturing_year, price, data_source }));
  }
  const image = photoMarkup(car);
  const priceLabel = car.data_source === "public" ? "Used listing price · INR" : car.auto_priced ? "Estimated ex-showroom price" : "Actual listing price · INR";
  const specs = [
    ["Engine", car.engine || (car.engine_capacity_cc ? `${formatNumber(car.engine_capacity_cc)} cc` : null)], ["Body style",car.body_style || null],
    ["Gearbox", car.gearbox || car.transmission], ["Trim",car.trim || car.variant],
    ["Brand / model", `${car.brand} ${car.model}`],
    ["Variant / year", `${car.variant || "—"}${car.manufacturing_year ? ` / ${car.manufacturing_year}` : ""}`],
    ["Engine capacity", car.engine_capacity_cc == null ? null : `${formatNumber(car.engine_capacity_cc)} cc`],
    ["Fuel / transmission", `${car.fuel_type} / ${car.transmission}`],
    ["Mileage", car.mileage_kmpl == null ? null : `${formatNumber(car.mileage_kmpl, 1)} km/l`],
    ["Maximum power", car.max_power_ps == null ? null : `${formatNumber(car.max_power_ps, 1)} PS`],
    ["Seating capacity", car.seating_capacity == null ? null : `${formatNumber(car.seating_capacity)} seats`],
    ["Catalogue price", money(car.price)],
    ["Inventory", car.quantity_available == null ? "Not recorded" : `${formatNumber(car.quantity_available)} available`]
  ];
  const reviews = result.feedback.map((review) => `<article class="review"><div class="row"><strong>${escapeHTML(review.customer_name || "Customer not linked")}</strong><span class="rating-stars" aria-label="${review.rating} out of 5">${"★".repeat(review.rating)}${"☆".repeat(5 - review.rating)}</span>${statusBadge(review.sentiment || "Not analyzed")} ${sourceBadge(review.data_source)}</div><p>${escapeHTML(review.review_text || "No written review.")}</p><small>${escapeHTML(review.review_date)}</small></article>`).join("");
  const financePrice = Number(car.price) || 0;
  return `<a class="back" href="#catalogue">${icon("arrow")} Back to catalogue</a>${pageHead("Car details", "Verified vehicle details, clear INR pricing and recorded model activity.", "")}
    <section class="car-product panel"><div class="vehicle-visual">${image}</div><div class="vehicle-copy"><div class="eyebrow">${escapeHTML(car.brand)} · ${sourceBadge(car.data_source)}</div><h2>${escapeHTML(car.model)} ${escapeHTML(car.variant)}</h2><p class="vehicle-subtitle">${escapeHTML(car.fuel_type)} · ${escapeHTML(car.transmission)} · ${car.seating_capacity == null ? "Seating not recorded" : `${formatNumber(car.seating_capacity)} seats`}</p><div class="price">${money(car.price)}<small>${priceLabel}</small></div>
    ${car.estimate_inr ? `<p class="estimate-note">Model estimate · ${money(car.estimate_inr)}</p>` : ""}
    <div class="finance-box"><div class="finance-head"><strong>Finance options</strong><span>Indicative, before interest</span></div><label class="finance-range-label" for="down-payment">Down payment <b data-down-payment>${money(financePrice * .25)}</b></label><input id="down-payment" class="finance-range" type="range" min="10" max="60" step="5" value="25" data-finance-price="${financePrice}" aria-label="Down payment percentage"><div class="finance-range-scale"><span>10%</span><span>60%</span></div><span class="finance-label">Number of instalments</span><div class="finance-terms">${[4,8,12,16].map((term,index)=>`<button type="button" class="finance-term ${index===0?"active":""}" data-finance-term="${term}" aria-pressed="${index===0}">${term} months <b data-monthly>${money((financePrice*.75)/4)} / mo</b></button>`).join("")}</div><p class="finance-disclaimer">Illustrative monthly amount; excludes interest, fees and lender approval.</p></div>
    <button class="button primary" data-action="review-car" data-car-id="${car.id}">Share feedback</button>
    ${Number(car.quantity_available)>0 ? `<button class="button primary" data-action="book-car" data-car-id="${car.id}">Book this car</button>` : `<p class="hint">Booking opens when stock is recorded.</p>`}
    ${adminMode() ? `<button class="button" data-action="edit-listing" data-car-id="${car.id}">Edit price or photo</button><button class="button danger" data-action="delete-car" data-car-id="${car.id}">Remove car</button>` : ""}</div></section>
    <section class="mini-metrics"><div class="mini-metric"><span>Completed orders</span><b>${formatNumber(result.sales.orders)}</b></div><div class="mini-metric"><span>Units sold</span><b>${formatNumber(result.sales.units)}</b></div><div class="mini-metric"><span>Recorded revenue</span><b>${money(result.sales.revenue_inr)}</b></div></section>
    <section class="details"><article class="panel panel-pad"><h2 class="detail-section-title">Specifications</h2><dl class="facts">${specs.filter(([,value])=>value!=null).map(([label, value]) => `<div><dt>${escapeHTML(label)}</dt><dd>${escapeHTML(value)}</dd></div>`).join("")}</dl></article>${priceHistoryChart(result, car)}</section>
    <section class="panel feedback-panel"><div class="panel-pad"><h2 class="detail-section-title">Customer feedback</h2>${reviews.length ? `<p class="hint">${formatNumber(reviews.length)} reviews for this variant</p>` : emptyState("No feedback is linked to this variant.")}</div>${reviews}</section>`;
}

async function renderPage(route) {
  if (viewer?.must_change_password && route !== "change-password") return changePasswordPage();
  if (route === "change-password") return viewer?.must_change_password ? changePasswordPage() : accountPage(adminPath ? "login" : "login");
  if (adminPath && !adminMode()) {
    if (viewer) return pageHead("Administrator access required","Sign out and use the administrator account.", "");
    return accountPage(setupOpen ? "setup" : "login");
  }
  if (["login","register"].includes(route) && !viewer) return accountPage(route);
  if (!adminMode() && !route.startsWith("car/") && route !== "catalogue") return showroom();
  if (route.startsWith("car/")) return carDetailsPage(route.slice(4));
  const page = pageLabels[route] ? route : "dashboard";
  const renderers = {
    dashboard: dashboardPage,
    catalogue: () => cataloguePage(page),
    inventory: () => inventoryPage(page),
    sales: () => salesPage(page),
    customers: () => customersPage(page),
    accounts: adminAccountsPage,
    activity: adminActivityPage,
    feedback: () => feedbackPage(page),
    reports: reportsPage,
    predictions: predictionsPage
  };
  return renderers[page]();
}

async function render() {
  const sequence = ++renderSequence;
  const route = window.location.hash.slice(1) || "dashboard";
  const page = route.startsWith("car/") ? "Car details" : (pageLabels[route] ? pageLabels[route] : pageLabels.dashboard);
  crumb.textContent = page;
  document.querySelectorAll("[data-dest]").forEach((link) => {
    const active = route === link.dataset.dest || (route.startsWith("car/") && link.dataset.dest === "catalogue");
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  sidebar.classList.remove("open");
  menuButton.setAttribute("aria-expanded", "false");
  main.innerHTML = `<div class="empty-state">Loading DriveWise India records…</div>`;
  try {
    const html = await renderPage(route);
    if (sequence === renderSequence) main.innerHTML = html;
  } catch (error) {
    if (sequence === renderSequence) {
      main.innerHTML = `${pageHead("Unable to load this page", "The API request failed.", `<button class="button" data-action="retry">Retry</button>`)}<div class="empty-state">${escapeHTML(error.message)}</div>`;
    }
  }
}

function dialogHead(title) {
  return `<div class="dialog-head"><div><div class="eyebrow">DriveWise India · workspace action</div><h2 id="dialog-title">${escapeHTML(title)}</h2></div><button type="button" class="icon-button" data-action="close-dialog" aria-label="Close dialog">${icon("close")}</button></div>`;
}

function showDialog(title, form) {
  dialog.innerHTML = `${dialogHead(title)}${form}`;
  dialog.showModal();
}

function field(name, label, type, attributes, value) {
  return `<label class="field">${escapeHTML(label)}<input name="${escapeHTML(name)}" type="${type || "text"}" ${attributes || ""} value="${escapeHTML(value == null ? "" : value)}"></label>`;
}

function formActions(submitLabel, disabled) {
  return `<p class="form-error" aria-live="polite"></p><div class="form-actions"><button type="button" class="button" data-action="close-dialog">Cancel</button><button type="submit" class="button primary" ${disabled ? "disabled" : ""}>${escapeHTML(submitLabel)}</button></div>`;
}

function newCarForm() {
  showDialog("Add car", `<form class="api-form" data-api-form="car"><div class="form-grid">
    ${field("brand", "Brand", "text", "required maxlength=\"100\"")}
    ${field("model", "Model", "text", "required maxlength=\"100\"")}
    ${field("variant", "Variant", "text", "maxlength=\"100\"")}
    ${field("manufacturing_year", "Manufacturing year", "number", "min=\"1886\" max=\"2200\"")}
    <label class="field">Fuel type<select name="fuel_type" required>${fuelOptions("Petrol")}</select></label>
    <label class="field">Transmission<select name="transmission" required><option>Manual</option><option>Automatic</option><option>Other</option></select></label>
    ${field("seating_capacity", "Seats", "number", "min=\"1\"")}
    ${field("engine_capacity_cc", "Engine capacity (cc)", "number", "min=\"1\"")}
    ${field("mileage_kmpl", "Mileage (km/l)", "number", "min=\"1\" step=\"0.1\"")}
    ${field("max_power_ps", "Maximum power (PS)", "number", "min=\"1\" step=\"0.1\"")}
    ${field("price", "Actual listing price (INR)", "number", "min=\"1\" step=\"1\" required")}
    <label class="field">Car photo<input type="file" name="photo" accept="image/jpeg,image/png,image/webp"></label>
  </div>${formActions("Save car")}</form>`);
}

function importCarsCsvForm() {
  showDialog("Import vehicle data", `<form class="api-form" data-api-form="csv-import"><div class="panel-pad"><p>Upload a UTF-8 CSV with columns for brand, model, fuel_type and transmission. Optional fields include variant, manufacturing_year, engine_capacity_cc, max_power_ps, mileage_kmpl, seating_capacity, price and image_url. Empty prices use the trained estimate; duplicates are skipped.</p><label class="field">CSV file<input type="file" name="file" accept=".csv,text/csv" required></label><p class="form-note">Up to 5 MB and 5,000 rows per import. <a href="/api/admin/cars/export.csv">Download the current CSV as a template</a>.</p></div>${formActions("Import cars")}</form>`);
}

function restockForm(carId, title) {
  showDialog("Record inventory", `<form class="api-form" data-api-form="inventory" data-car-id="${escapeHTML(carId)}"><div class="form-grid">
    <div class="field full"><strong>${escapeHTML(title)}</strong><small>Current stock is unknown until you record it.</small></div>
    ${field("quantity_change", "Units to add", "number", "min=\"1\" step=\"1\" required")}
    ${field("reorder_level", "Reorder level", "number", "min=\"0\" step=\"1\"")}
    <label class="field full">Notes<textarea name="notes" rows="2" maxlength="500"></textarea></label>
  </div>${formActions("Record stock")}</form>`);
}

function customerForm() {
  showDialog("Add customer", `<form class="api-form" data-api-form="customer"><div class="form-grid">
    ${field("name", "Customer name", "text", "required maxlength=\"200\"")}
    ${field("city", "City", "text", "maxlength=\"100\"")}
    ${field("phone", "Phone", "tel", "maxlength=\"40\"")}
    ${field("email", "Email", "email", "maxlength=\"254\"")}
  </div>${formActions("Save customer")}</form>`);
}

async function carAndCustomerOptions() {
  const results = await Promise.all([
    allPages("/api/cars"),
    allPages("/api/customers")
  ]);
  return { cars: results[0], customers: results[1] };
}

async function feedbackForm() {
  const data = await carAndCustomerOptions();
  const carOptions = data.cars.map((car) => `<option value="${car.id}">${escapeHTML(carTitle(car))}</option>`).join("");
  const customerOptions = data.customers.map((customer) => `<option value="${customer.id}">${escapeHTML(customer.name)}</option>`).join("");
  showDialog("Add feedback", `<form class="api-form" data-api-form="feedback"><div class="form-grid">
    <label class="field full">Car<select name="car_id" required>${carOptions}</select></label>
    <label class="field full">Customer<select name="customer_id"><option value="">Not linked</option>${customerOptions}</select></label>
    <label class="field">Rating<select name="rating" required><option value="5">5 stars</option><option value="4">4 stars</option><option value="3">3 stars</option><option value="2">2 stars</option><option value="1">1 star</option></select></label>
    ${field("review_date", "Review date", "date", "required", localDate())}
    <label class="field full">Review<textarea name="review_text" rows="4" maxlength="5000"></textarea></label>
  </div>${formActions("Save feedback")}</form>`);
}

function localDate() {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

async function saleForm() {
  const [data, bookingResult] = await Promise.all([
    carAndCustomerOptions(),
    adminMode() ? api("/api/bookings") : Promise.resolve({ items: [] })
  ]);
  const pendingBookings = bookingResult.items || [];
  const pendingBookingCards = pendingBookings.map((booking) => `<article class="pending-booking-card"><div class="pending-booking-photo">${photoMarkup(booking,true)}</div><div class="pending-booking-details"><strong>${escapeHTML(booking.customer_name)}</strong><span>${escapeHTML(`${booking.brand} ${booking.model} ${booking.variant}`)}</span><small>${formatNumber(booking.quantity)} × ${money(booking.unit_price)} · ${escapeHTML(booking.requested_at)}</small><small>Payment: ${escapeHTML(booking.payment_status || "Pending")}</small></div><div class="pending-booking-actions"><button class="button" type="button" data-action="edit-payment" data-payment-kind="booking" data-record-id="${booking.id}" data-payment-status="${escapeHTML(booking.payment_status || "Pending")}">Update payment</button><button class="button primary" type="button" data-action="confirm-booking" data-booking-id="${booking.id}">Record this sale</button></div></article>`).join("");
  const stockedCars = data.cars.filter((car) => Number(car.quantity_available) > 0);
  const carOptions = stockedCars.map((car) => `<option value="${car.id}" data-price="${car.price}">${escapeHTML(carTitle(car))} · ${formatNumber(car.quantity_available)} available</option>`).join("");
  const customerOptions = data.customers.map((customer) => `<option value="${customer.id}">${escapeHTML(customer.name)}</option>`).join("");
  showDialog("Record sale", `${adminMode() ? `<section class="pending-booking-section"><div class="pending-booking-heading"><div><h3>Pending bookings</h3><p>Confirm a customer booking to record it as a sale.</p></div><span class="badge">${pendingBookings.length} pending</span></div>${pendingBookingCards || `<p class="form-note">No pending customer bookings.</p>`}</section>` : ""}<form class="api-form" data-api-form="sale"><div class="form-grid">
    <label class="field full">Car<select name="car_id" required ${stockedCars.length ? "" : "disabled"}>${carOptions || '<option value="">No recorded stock — update inventory first</option>'}</select></label>
    <label class="field full">Customer<select name="customer_id" required>${customerOptions}</select></label>
    ${field("sale_date", "Sale date", "date", "required", localDate())}
    ${field("quantity", "Quantity", "number", "min=\"1\" value=\"1\" required")}
    ${field("unit_price", "Unit price (INR)", "number", "min=\"0\" step=\"1\" required", stockedCars.length ? stockedCars[0].price : "")}
    ${field("discount", "Discount (INR)", "number", "min=\"0\" step=\"1\" value=\"0\"")}
    ${field("tax", "Tax (INR)", "number", "min=\"0\" step=\"1\" value=\"0\"")}
    <label class="field">Payment method<select name="payment_method" required><option>UPI</option><option>Card</option><option>Cash</option><option>Finance</option><option>Other</option></select></label>
    <label class="field">Payment status<select name="payment_status"><option>Paid</option><option>Pending</option><option>Partial</option></select></label>
  </div><div class="form-total"><span>Sale total</span><strong data-sale-total>—</strong></div><p class="form-note">The sale is saved with its stock movement in one database transaction.</p>${formActions("Save sale", !stockedCars.length || !data.customers.length)}</form>`);
  updateSaleTotal(dialog.querySelector("[data-api-form='sale']"));
}

function forecastForm() {
  showDialog("Run sales forecast", `<form class="api-form" data-api-form="forecast"><div class="form-grid">
    <label class="field">Training source<select name="source"><option value="manual">Manual sales only</option><option value="all">All completed sales</option></select></label>
    ${field("horizon", "Forecast horizon (months)", "number", "min=\"1\" max=\"12\" value=\"6\" required")}
    <p class="form-note full">Requires 24 months of completed history. Forecasts are aggregate, not per car, and do not represent market demand.</p>
  </div>${formActions("Generate forecast")}</form>`);
}

function updateSaleTotal(form) {
  if (!form) return;
  const quantity = Number(form.elements.quantity.value) || 0;
  const price = Number(form.elements.unit_price.value) || 0;
  const discount = Number(form.elements.discount.value) || 0;
  const tax = Number(form.elements.tax.value) || 0;
  const total = Math.max(0, quantity * price - discount + tax);
  const totalElement = form.querySelector("[data-sale-total]");
  if (totalElement) totalElement.textContent = money(total);
}

function formPayload(form) {
  const values = Object.fromEntries(new FormData(form).entries());
  return values;
}

async function submitApiForm(form) {
  const kind = form.dataset.apiForm;
  const errorElement = form.querySelector(".form-error");
  const submitButton = form.querySelector('button[type="submit"]');
  errorElement.textContent = "";
  submitButton.disabled = true;
  try {
    const values = formPayload(form);
    let result;
    if (["login","setup","register"].includes(kind)) {
      const auth = await api("/api/account/"+kind,{method:"POST",body:JSON.stringify(values)});
      await refreshAccount();
      const id = sessionStorage.getItem("returnCar");
      sessionStorage.removeItem("returnCar");
      location.hash = auth.must_change_password ? "change-password" : id && !adminPath ? "car/"+encodeURIComponent(id) : "dashboard";
      await render();
      return;
    }
    if (kind === "payment-update") {
      const recordKind = form.dataset.recordKind;
      const path = recordKind === "booking"
        ? `/api/bookings/${form.dataset.recordId}/payment`
        : `/api/sales/${form.dataset.recordId}/payment`;
      await api(path, { method: "POST", body: JSON.stringify(values) });
      dialog.close();
      announce("Payment status updated. Booking and sale totals are unchanged.");
      await render();
      return;
    }
    if (kind === "change-password") {
      await api("/api/account/password", { method: "POST", body: JSON.stringify(values) });
      await refreshAccount();
      location.hash = "dashboard";
      announce("Password updated. You can continue.");
      await render();
      return;
    }
    if (kind === "admin-create") {
      await api("/api/admin/accounts", { method: "POST", body: JSON.stringify(values) });
      announce("Administrator account created.");
      await render();
      return;
    }
    if (kind === "csv-import") {
      const response = await fetch("/api/admin/cars/import.csv", { method: "POST", body: new FormData(form) });
      result = await response.json();
      if (!response.ok) throw new Error(result.error || "CSV import failed.");
      dialog.close();
      await render();
      const errors = result.errors.map((message) => `<li>${escapeHTML(message)}</li>`).join("");
      showDialog("CSV import complete", `<div class="panel-pad"><p><strong>${formatNumber(result.inserted)}</strong> cars imported · <strong>${formatNumber(result.duplicates)}</strong> duplicates skipped · ${formatNumber(result.rows_read)} rows read.</p>${errors ? `<h3>Rows needing attention</h3><ul class="import-errors">${errors}</ul>` : `<p class="hint">All accepted rows were added successfully.</p>`}<button class="button primary" data-action="close-dialog">Done</button></div>`);
      return;
    }
    if (kind === "listing") {
      const response = await fetch("/api/cars/"+form.dataset.carId+"/listing",{method:"POST",body:new FormData(form)});
      if (!response.ok) throw new Error((await response.json()).error);
    } else if (kind === "car") {
      const photo = values.photo;
      delete values.photo;
      if (values.price !== "") values.price = Number(values.price);
      else delete values.price;
      if (values.manufacturing_year) values.manufacturing_year = Number(values.manufacturing_year);
      else delete values.manufacturing_year;
      if (values.seating_capacity) values.seating_capacity = Number(values.seating_capacity);
      else delete values.seating_capacity;
      for (const key of ["engine_capacity_cc", "mileage_kmpl", "max_power_ps"]) {
        if (values[key]) values[key] = Number(values[key]);
        else delete values[key];
      }
      result = await api("/api/cars", { method: "POST", body: JSON.stringify(values) });
      if (photo && photo.size) {
        const upload = new FormData();
        upload.append("photo", photo);
        const response = await fetch(`/api/cars/${result.car.id}/listing`, { method: "POST", body: upload });
        if (!response.ok) throw new Error((await response.json()).error || "Photo upload failed.");
      }
      location.hash = "car/"+result.car.id;
    } else if (kind === "inventory") {
      values.quantity_change = Number(values.quantity_change);
      if (values.reorder_level) values.reorder_level = Number(values.reorder_level);
      else delete values.reorder_level;
      result = await api(`/api/inventory/${form.dataset.carId}/adjustments`, { method: "POST", body: JSON.stringify(values) });
    } else if (kind === "customer") {
      result = await api("/api/customers", { method: "POST", body: JSON.stringify(values) });
    } else if (kind === "booking") {
      const booking = {car_id:Number(form.dataset.carId),quantity:Number(values.quantity),payment_method:values.payment_method,payment_status:values.payment_status || "Pending"};
      if (values.customer_id) booking.customer_id = Number(values.customer_id);
      result = await api("/api/bookings", { method: "POST", body: JSON.stringify(booking) });
    } else if (kind === "feedback") {
      values.car_id = Number(values.car_id);
      values.customer_id = values.customer_id ? Number(values.customer_id) : null;
      values.rating = Number(values.rating);
      result = await api("/api/feedback", { method: "POST", body: JSON.stringify(values) });
    } else if (kind === "sale") {
      ["car_id", "customer_id", "quantity", "unit_price", "discount", "tax"].forEach((key) => {
        if (values[key] !== "") values[key] = Number(values[key]);
      });
      if (values.discount === "") delete values.discount;
      if (values.tax === "") delete values.tax;
      result = await api("/api/sales", { method: "POST", body: JSON.stringify(values) });
    } else if (kind === "forecast") {
      values.horizon = Number(values.horizon);
      result = await api("/api/predictions/forecast", { method: "POST", body: JSON.stringify(values) });
    }
    dialog.close();
    announce(kind === "forecast" ? "Forecasts generated and stored separately from sales." : kind === "booking" ? "Booking request sent to the administrator for confirmation." : "Changes saved to the database.");
    await render();
    if (kind === "forecast" && result && result.training_source) {
      announce(`Forecast stored using ${result.training_source} sales history.`);
    }
  } catch (error) {
    errorElement.textContent = error.message;
    submitButton.disabled = false;
  }
}

async function handleAction(action) {
  const name = action.dataset.action;
  if (name === "toggle-admin-account") {
    const isActive = action.dataset.isActive === "true";
    const nextActive = !isActive;
    if (!confirm(`${nextActive ? "Reactivate" : "Disable"} this administrator account?`)) return;
    await api(`/api/admin/accounts/${action.dataset.accountId}/status`, { method: "POST", body: JSON.stringify({ is_active: nextActive }) });
    announce(nextActive ? "Administrator reactivated." : "Administrator disabled; their sessions were revoked.");
    return render();
  }
  if (name === "reset-admin-password") {
    if (!confirm("Generate a one-time temporary password for this administrator?")) return;
    const result = await api(`/api/admin/accounts/${action.dataset.accountId}/reset-password`, { method: "POST", body: JSON.stringify({}) });
    return showDialog("Temporary password generated", `<div class="panel-pad"><p>Share this password securely. It is shown once, and the account must change it at next sign-in.</p><label class="field">Temporary password<input class="temporary-password" readonly value="${escapeHTML(result.temporary_password)}"></label><div class="actions"><button class="button" data-action="copy-temporary-password" data-password="${escapeHTML(result.temporary_password)}">Copy password</button><button class="button primary" data-action="close-dialog">Done</button></div></div>`);
  }
  if (name === "copy-temporary-password") {
    try {
      await navigator.clipboard.writeText(action.dataset.password);
    } catch {
      const input = dialog.querySelector(".temporary-password");
      input.select();
      document.execCommand("copy");
    }
    announce("Temporary password copied.");
    return;
  }
  if (name === "import-cars-csv") return importCarsCsvForm();
  if (name === "edit-payment") {
    const kind = action.dataset.paymentKind;
    const recordKind = kind === "booking" ? "booking" : "sale";
    showDialog("Update payment status", `<form class="api-form" data-api-form="payment-update" data-record-kind="${recordKind}" data-record-id="${escapeHTML(action.dataset.recordId)}"><div class="form-grid"><p class="form-note full">This changes payment tracking only. It does not confirm a booking, create a sale, or change revenue totals.</p><label class="field full">Payment status<select name="payment_status"><option value="Pending" ${action.dataset.paymentStatus === "Pending" ? "selected" : ""}>Pending</option><option value="Partial" ${action.dataset.paymentStatus === "Partial" ? "selected" : ""}>Partial</option><option value="Paid" ${action.dataset.paymentStatus === "Paid" ? "selected" : ""}>Paid</option></select></label></div>${formActions("Save payment status")}</form>`);
    return;
  }
  if (name === "edit-listing") return listingForm(action.dataset.carId);
  if (name === "review-car") return reviewCar(action.dataset.carId);
  if (name === "book-car") return bookingForm(await api(`/api/cars/${action.dataset.carId}`).then(result=>result.car));
  if (name === "logout") {
    await api("/api/account/logout",{method:"POST"});
    await refreshAccount();
    location.hash = "dashboard";
    await render();
    return;
  }
  if (name === "close-dialog") {
    dialog.close();
  } else if (name === "retry") {
    await render();
  } else if (name === "chart-mode") {
    chartMetric = action.dataset.mode;
    await render();
  } else if (name === "page") {
    offsets[action.dataset.route] = Number(action.dataset.offset);
    await render();
  } else if (name === "new-car") {
    newCarForm();
  } else if (name === "restock") {
    restockForm(action.dataset.carId, action.dataset.carTitle);
  } else if (name === "new-customer") {
    customerForm();
  } else if (name === "new-feedback") {
    await feedbackForm();
  } else if (name === "new-sale") {
    await saleForm();
  } else if (name === "new-forecast") {
    forecastForm();
  } else if (name === "analyze-feedback" || name === "reanalyze-feedback") {
    const force = name === "reanalyze-feedback";
    const result = await api("/api/feedback/analyze", {
      method: "POST",
      body: JSON.stringify({ force: force })
    });
    announce(`${formatNumber(result.processed)} reviews analyzed using the rule-based heuristic.`);
    await render();
  } else if (name === "cancel-sale") {
    await api(`/api/sales/${action.dataset.saleId}/cancel`, { method: "POST" });
    announce("Sale cancelled and stock restored.");
    await render();
  } else if (name === "confirm-booking") {
    await api(`/api/bookings/${action.dataset.bookingId}/confirm`, { method: "POST" });
    announce("Booking confirmed and recorded as a sale.");
    if (dialog.open) dialog.close();
    await render();
  } else if (name === "reject-booking") {
    await api(`/api/bookings/${action.dataset.bookingId}/reject`, { method: "POST" });
    announce("Booking request rejected.");
    await render();
  } else if (name === "delete-car") {
    if (confirm("Remove this car? Cars with sales history are protected.")) {
      await api(`/api/cars/${action.dataset.carId}`, { method: "DELETE" });
      location.hash = "catalogue";
      await render();
    }
  }
}

document.querySelectorAll("[data-icon]").forEach((element) => {
  element.outerHTML = icon(element.dataset.icon);
});

document.addEventListener("click", (event) => {
  const passwordToggle = event.target.closest("[data-password-toggle]");
  if (passwordToggle) {
    const input = passwordToggle.closest(".password-control").querySelector("input");
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    passwordToggle.textContent = visible ? "Hide" : "Show";
    passwordToggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
    passwordToggle.setAttribute("aria-pressed", String(visible));
    return;
  }
  const financeTerm = event.target.closest("[data-finance-term]");
  if (financeTerm) {
    const box = financeTerm.closest(".finance-box");
    box.querySelectorAll("[data-finance-term]").forEach((button) => {
      const active = button === financeTerm;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    updateFinanceEstimate(box);
    return;
  }
  const action = event.target.closest("[data-action]");
  if (!action) return;
  event.preventDefault();
  handleAction(action).catch((error) => announce(error.message));
});

document.addEventListener("submit", (event) => {
  const search = event.target.closest("[data-search-form]");
  if (search) {
    event.preventDefault();
    const route = search.dataset.searchForm;
    filters[route] = Object.fromEntries(new FormData(search).entries());
    offsets[route] = 0;
    render();
    return;
  }
  const form = event.target.closest("[data-api-form]");
  if (form) {
    event.preventDefault();
    submitApiForm(form);
  }
});

document.addEventListener("change", (event) => {
  const form = event.target.closest("[data-api-form='sale']");
  if (!form) return;
  if (event.target.name === "car_id") {
    const option = event.target.selectedOptions[0];
    if (option && option.dataset.price) {
      form.elements.unit_price.value = option.dataset.price;
    }
  }
  updateSaleTotal(form);
});

document.addEventListener("input", (event) => {
  const financeRange = event.target.closest("[data-finance-price]");
  if (financeRange) {
    updateFinanceEstimate(financeRange.closest(".finance-box"));
    return;
  }
  const form = event.target.closest("[data-api-form='sale']");
  if (form) updateSaleTotal(form);
});

function updateFinanceEstimate(box) {
  if (!box) return;
  const range = box.querySelector("[data-finance-price]");
  const price = Number(range?.dataset.financePrice) || 0;
  const deposit = price * (Number(range?.value) || 25) / 100;
  box.querySelector("[data-down-payment]").textContent = money(deposit);
  const months = Number(box.querySelector("[data-finance-term].active")?.dataset.financeTerm) || 4;
  box.querySelectorAll("[data-monthly]").forEach((element) => {
    element.textContent = `${money((price - deposit) / months)} / mo`;
  });
}

menuButton.addEventListener("click", () => {
  const open = sidebar.classList.toggle("open");
  menuButton.setAttribute("aria-expanded", String(open));
});
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) dialog.close();
});
refreshAccount().then(() => {
  window.addEventListener("hashchange", render);
  return render();
}).catch(error => { main.textContent = error.message; });
