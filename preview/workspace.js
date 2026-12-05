"use strict";

let viewer = null;
let setupOpen = false;
const adminPath = location.pathname === "/admin";

function adminMode() {
  return adminPath && viewer?.role === "admin";
}

function accountPage(action) {
  const setup = action === "setup";
  const register = action === "register";
  const adminLogin = adminPath && !setup;
  const title = setup ? "Create the administrator account" : register ? "Create your account" : adminLogin ? "Administrator sign in" : "Welcome back";
  const subtitle = setup ? "Set up secure access to your dealership workspace." : register ? "Create an account to save your activity and share feedback." : adminLogin ? "Sign in to manage vehicles, prices and dealership activity." : "Sign in to continue exploring the car catalogue.";
  const storyTitle = register ? "Your next car starts here." : adminLogin || setup ? "Your dealership, in good hands." : "A clearer way to explore cars.";
  return `<section class="auth-layout">
    <aside class="auth-story"><a class="auth-brand" href="/" aria-label="DriveWise India home"><img class="brand-mark" src="/preview/drivewise-mark.svg" alt=""><span class="brand-wordmark"><strong>DriveWise</strong><small>INDIA</small></span></a><span class="auth-kicker">${adminLogin || setup ? "DEALERSHIP WORKSPACE" : "INDIAN CAR CATALOGUE"}</span><h2>${storyTitle}</h2><p>${adminLogin || setup ? "Keep vehicle records, pricing, inventory and customer feedback together in one workspace." : "Compare verified vehicle details and INR prices, then share feedback on the cars you explore."}</p><div class="auth-points"><span><i>✓</i> INR price details</span><span><i>✓</i> Car photos and specifications</span><span><i>✓</i> Feedback linked to each car</span></div><div class="auth-orbit auth-orbit-one"></div><div class="auth-orbit auth-orbit-two"></div></aside>
    <div class="account-panel"><span class="auth-label">${setup ? "FIRST-TIME SETUP" : adminLogin ? "ADMIN ACCESS" : register ? "GET STARTED" : "YOUR ACCOUNT"}</span><h1>${title}</h1><p class="auth-subtitle">${subtitle}</p>
    <form class="api-form auth-form" data-api-form="${action}"><div class="auth-fields">
    ${setup || register ? field("name","Your name","text","required maxlength=120 autocomplete=name") : ""}
    ${field("email","Email address","email","required autocomplete=email")}
    <label class="field password-field"><span>Password</span><span class="password-control"><input name="password" type="password" ${setup || register ? "required minlength=10 maxlength=256 autocomplete=new-password" : "required autocomplete=current-password"}><button type="button" data-password-toggle aria-label="Show password" aria-pressed="false">Show</button></span>${setup || register ? '<small>Use at least 10 characters.</small>' : ""}</label>
    ${setup ? field("token","Setup code from the server terminal","password","required autocomplete=off") : ""}
    </div><p class="form-error" role="alert" aria-live="polite"></p><button class="button primary auth-submit" type="submit">${setup ? "Create administrator" : register ? "Create account" : "Sign in"}<span aria-hidden="true">→</span></button></form>
    <div class="auth-switch">${adminPath ? '<a href="/">← Browse catalogue</a>' : register ? '<span>Already registered?</span> <a href="#login">Sign in</a>' : '<span>New to DriveWise India?</span> <a href="#register">Create an account</a>'}</div></div>
  </section>`;
}

function changePasswordPage() {
  return `<section class="account-panel panel panel-pad"><span class="auth-label">PASSWORD UPDATE REQUIRED</span><h1>Choose a new password</h1><p class="auth-subtitle">Your administrator gave you a temporary password. Set a private password before continuing.</p><form class="api-form auth-form" data-api-form="change-password"><div class="auth-fields">${field("current_password","Temporary password","password","required autocomplete=current-password")}${field("new_password","New password","password","required minlength=10 maxlength=256 autocomplete=new-password")}</div><p class="form-error" role="alert" aria-live="polite"></p><button class="button primary auth-submit" type="submit">Save new password</button></form></section>`;
}

function photoMarkup(car, small=false) {
  if (!car.image_url) return `<div class="photo-missing ${small ? "thumbnail" : ""}">${small ? "No photo" : "Vehicle photo pending"}</div>`;
  const subject = car.photo_model || carTitle(car);
  const label = car.reference_only ? "Reference photo · " + subject : car.photo_model ? "Model-family photo · " + subject : "Listing photo";
  return `<figure class="car-photo ${small ? "thumbnail" : ""}"><img loading="lazy" src="${escapeHTML(car.image_url)}" alt="${escapeHTML(label)}">
    ${small ? "" : `<figcaption>${escapeHTML(label)} ${car.photo_source ? `· <a href="${escapeHTML(car.photo_source)}" target="_blank" rel="noopener">Photo source</a>` : ""}</figcaption>`}</figure>`;
}

function fuelChart(summary) {
  const maximum = Math.max(1,...summary.fuels.map(f=>f.variants));
  return `<article class="panel panel-pad"><h2>Variants by fuel type</h2><div class="fuel-chart">${summary.fuels.map(f=>
    `<div><span>${escapeHTML(f.fuel_type)}</span><i style="width:${100*f.variants/maximum}%"></i><b>${formatNumber(f.variants)}</b></div>`).join("")}</div></article>`;
}

async function showroom() {
  const [summary, stats, monthly] = await Promise.all([api("/api/catalogue-summary"),api("/api/dashboard"),api("/api/reports/monthly-sales?months=12")]);
  const featured = summary.featured.filter(c=>!c.reference_only && c.image_url).slice(0,4);
  return `${pageHead("Catalogue overview","Indian car prices and recorded dealership activity.",'<a class="button primary" href="#catalogue">Browse cars →</a>')}
    <section class="metrics showroom-kpis">
    ${metricCard("Catalogue variants",formatNumber(summary.prices.variants),summary.prices.brands+" brands","car")}
    ${metricCard("Starting price",money(summary.prices.minimum),"Delhi ex-showroom catalogue","receipt")}
    ${metricCard("Completed revenue",money(stats.sales.revenue_inr),formatNumber(stats.sales.units)+" units sold","trend")}
    ${metricCard("Customer reviews",formatNumber(stats.feedback.reviews),stats.feedback.average_rating == null ? "Awaiting first rating" : stats.feedback.average_rating+" / 5 average","star")}</section>
    <section class="details">${donutSvg(summary.fuels)}<article class="panel panel-pad"><h2>Monthly revenue</h2>${chartSvg(monthly.items)}</article></section>
    ${featured.length ? `<h2 class="shelf-title">Explore cars</h2><section class="car-shelf">${featured.map(c=>`<a class="panel" href="#car/${c.id}">${photoMarkup(c,true)}<strong>${escapeHTML(c.brand+" "+c.model)}</strong><small>${escapeHTML(c.variant)}</small><b>${money(c.price)}</b></a>`).join("")}</section>` : ""}`;
}

async function refreshAccount() {
  const state = await api("/api/account");
  viewer = state.account;
  setupOpen = state.needs_admin;
  document.querySelectorAll("[data-dest]").forEach(a=>{
    a.hidden = !adminMode() && !["dashboard","catalogue"].includes(a.dataset.dest);
  });
  document.querySelectorAll(".nav-title").forEach(label => {
    label.hidden = !adminMode() && label.textContent.trim() === "Insights";
  });
  document.querySelectorAll(".admin-nav-title").forEach(label => { label.hidden = !adminMode(); });
  document.querySelector("#account-bar").innerHTML = `${viewer ? `<span>${escapeHTML(viewer.name)}</span><button class="button" data-action="logout">Sign out</button>` : '<a class="button" href="#login">Sign in</a>'}
    ${adminPath ? '<a class="button" href="/">Showroom</a>' : '<a class="button" href="/admin">Admin</a>'}
    ${!viewer && !adminPath ? '<a class="button primary" href="#register">Sign up</a>' : ""}`;
}

function listingForm(carId) {
  showDialog("Edit listing", `<form class="api-form" data-api-form="listing" data-car-id="${Number(carId)}">
   <div class="form-grid">${field("price","New listing price (₹)","number","min=0 step=0.01")}
   <label class="field">Car photo<input type="file" name="photo" accept="image/jpeg,image/png,image/webp"></label></div>
   ${formActions("Save listing")}</form>`);
}

function reviewCar(carId) {
  if (!viewer) {
    sessionStorage.setItem("returnCar",String(carId));
    location.hash = "login";
    return;
  }
  showDialog("Share feedback",`<form class="api-form" data-api-form="feedback"><input type="hidden" name="car_id" value="${Number(carId)}">
   <input type="hidden" name="review_date" value="${localDate()}"><div class="form-grid">
   <label class="field">Rating<select name="rating">${[5,4,3,2,1].map(n=>`<option value="${n}">${n} / 5</option>`).join("")}</select></label>
   <label class="field full">Issue or suggested improvement<textarea name="review_text" required maxlength="5000" rows="4"></textarea></label></div>
   ${formActions("Submit feedback")}</form>`);
}

async function bookingForm(car) {
  if (!viewer) {
    sessionStorage.setItem("returnCar",String(car.id));
    location.hash="login";
    return;
  }
  const customerPicker = adminMode()
    ? await api("/api/customers?limit=200").then((data) => `<label class="field full">Customer<select name="customer_id" required>${data.items.map((customer) => `<option value="${customer.id}">${escapeHTML(customer.name)} · ${escapeHTML(customer.email || "customer")}</option>`).join("")}</select></label>`)
    : "";
  showDialog("Book this car",`<form class="api-form" data-api-form="booking" data-car-id="${car.id}">
    <div class="form-grid"><div class="field full"><strong>${escapeHTML(carTitle(car))}</strong><small>${money(car.price)} · ${escapeHTML(String(car.quantity_available))} available</small></div>
    ${field("quantity","Quantity","number","min=1 max="+Number(car.quantity_available)+" value=1 required")}
    <label class="field">Payment method<select name="payment_method"><option>UPI</option><option>Card</option><option>Finance</option><option>Other</option></select></label>
    <label class="field">Payment status<select name="payment_status"><option value="Pending">Pending</option><option value="Paid">Paid</option><option value="Partial">Partial</option></select><small>Choose Paid only if payment has already been received. No online payment is processed here.</small></label>${customerPicker}</div>
    ${formActions("Place booking")}</form>`);
}
