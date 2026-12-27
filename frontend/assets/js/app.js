/** InvenTrack browser application. Page rendering and actions are kept in named functions. */
import { apiRequest, getAuthToken, saveAuthSession, clearAuthSession, getAuthUser } from "./api.js";


const state = {
  products: [],
  invoices: [],
  lossCases: [],
  policies: { max_discount_percent: 10, gst_percent: 5 },
  cart: new Map(),
  activeLossFilter: "All",
  revenueChart: null,
  profitCharts: [],
};

const currency = (value) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value || 0));
const byId = (id) => document.getElementById(id);
const dateTime = (value) => value ? new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";


function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[character]));
}

function showToast(message) {
  const toast = byId("toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("show"), 2600);
}
function emptyMessage(title, description) {
  return `<div class="empty-state"><span>i</span><h3>${escapeHtml(title)}</h3><p>${escapeHtml(description)}</p></div>`;
}


async function loadAppData() {
  const [products, invoices, cases, policies] = await Promise.all([
    apiRequest("/api/products"), apiRequest("/api/invoices"),
    // Loss cases are owner-only; asking as staff would fail the whole page.
    getAuthUser()?.role === "staff" ? [] : apiRequest("/api/loss-cases"), apiRequest("/api/policies"),
  ]);
  state.products = products;
  state.invoices = invoices;
  state.lossCases = cases;
  state.policies = policies;
  renderAll();
}

function renderAll() {
  renderOverview();
  renderInventory();
  renderBillingProducts();
  renderInvoiceHistory();
  renderLossCases();
  renderPolicyForm();
  renderAuditLog();
  renderCart();
  if (byId("page-profit-analytics").classList.contains("active")) renderProfitAnalytics();
}

function navigateTo(pageName) {
  document.querySelectorAll(".page-section").forEach((section) => section.classList.remove("active"));
  const target = byId(`page-${pageName}`);
  if (!target) return;
  target.classList.add("active");
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.page === pageName));
  const activeButton = document.querySelector(`.nav-item[data-page="${pageName}"]`);
  byId("page-name").textContent = activeButton ? [...activeButton.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE).map((node) => node.textContent).join("").trim() : pageName;
  byId("sidebar").classList.remove("open");
  if (pageName === "audit") renderAuditLog();
  if (pageName === "profit-analytics") renderProfitAnalytics();
}
function bindNavigation() {
  document.body.addEventListener("click", (event) => {
    const pageButton = event.target.closest("[data-page]");
    if (pageButton) navigateTo(pageButton.dataset.page);
  });
  byId("mobile-menu").addEventListener("click", () => byId("sidebar").classList.toggle("open"));
}


async function renderOverview() {
  // Use the visitor's local clock and update before waiting for the summary API.
  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const heading = document.querySelector("#page-overview .page-heading h1");
  const dateLabel = document.querySelector("#page-overview .page-heading .eyebrow");
  if (heading) heading.innerHTML = greeting + ", " + escapeHtml(getAuthUser()?.store_name || "Store owner") + ' <span class="wave">👋</span>';
  if (dateLabel) dateLabel.textContent = now.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).toUpperCase();

  // Fetch dashboard data only after the greeting has already been refreshed.
  const data = await apiRequest("/api/summary");
  byId("metric-revenue").textContent = currency(data.revenue);
  byId("metric-invoices").textContent = data.invoice_count;
  byId("metric-impact").textContent = currency(data.potential_impact);
  byId("metric-low-stock").textContent = data.low_stock_count;
  byId("low-stock-nav").textContent = data.low_stock_count;
  byId("open-case-nav").textContent = data.open_cases;

  const attentionItems = [];
  if (data.open_cases) attentionItems.push({ icon: "!", style: "", title: `${data.open_cases} loss case${data.open_cases > 1 ? "s" : ""} open for review`, subtitle: "Review case evidence and update its status." });
  if (data.low_stock_count) attentionItems.push({ icon: "!", style: "blue", title: `${data.low_stock_count} product${data.low_stock_count > 1 ? "s" : ""} at low-stock level`, subtitle: "Check stock and consider replenishment." });
  byId("attention-list").innerHTML = attentionItems.length ? attentionItems.map((item) => `
    <div class="attention-item"><span class="attention-icon ${item.style}">${item.icon}</span><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.subtitle)}</small></div></div>`).join("") : emptyMessage("All caught up", "No items need attention right now.");

  byId("recent-invoices").innerHTML = data.recent_invoices.length ? data.recent_invoices.map((invoice) => {
    const date = invoice.created_at ? new Date(invoice.created_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short" }) : "—";
    return `<tr><td class="invoice-name">${escapeHtml(invoice.invoice_number)}</td><td>${date}</td><td>${currency(invoice.total)}</td></tr>`;
  }).join("") : `<tr><td colspan="3">No invoices yet. Try Billing & POS.</td></tr>`;
  const stockToShow = state.products.slice().sort((a, b) => (a.stock / Math.max(1, a.max_stock || a.reorder_level * 3)) - (b.stock / Math.max(1, b.max_stock || b.reorder_level * 3))).slice(0, 5);
  byId("stock-health").innerHTML = stockToShow.length ? stockToShow.map((product) => {
    const maxStock = Math.max(1, product.max_stock || product.reorder_level * 3);
    const percent = Math.max(4, Math.min(100, product.stock / maxStock * 100));
    const low = product.stock <= product.reorder_level;
    return `<div class="stock-health-item"><div class="stock-info"><strong>${escapeHtml(product.name)}</strong><small>${product.stock} units left · reorder at ${product.reorder_level}</small><div class="stock-bar"><span style="width:${percent}%"></span></div></div><span class="status-pill ${low ? "status-low" : "status-good"}">${low ? "Low" : "Healthy"}</span></div>`;
  }).join("") : `<p class="metric-foot">Add products to see stock health here.</p>`;
  renderRevenueChart(data.recent_invoices);
}
function renderRevenueChart(invoices) {
  const canvas = byId("revenue-chart");
  if (!canvas || typeof Chart === "undefined") return;
  const labels = invoices.length ? invoices.slice().reverse().map((invoice) => invoice.invoice_number.slice(-6)) : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const amounts = invoices.length ? invoices.slice().reverse().map((invoice) => invoice.total) : [0, 0, 0, 0, 0, 0, 0];
  if (state.revenueChart) state.revenueChart.destroy();
  state.revenueChart = new Chart(canvas, {
    type: "line",
    data: { labels, datasets: [{ label: "Invoice total", data: amounts, borderColor: "#B6FF3B", backgroundColor: "rgba(182,255,59,.12)", fill: true, tension: .35, pointRadius: 3, pointBackgroundColor: "#B6FF3B" }] },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (context) => currency(context.raw) } } }, scales: { x: { grid: { display: false }, ticks: { color: "#9aa6b5", font: { size: 10 } } }, y: { beginAtZero: true, grid: { color: "#f0f2f6" }, ticks: { color: "#9aa6b5", font: { size: 10 }, callback: (value) => `₹${value}` } } } },
  });
}

async function renderProfitAnalytics() {
  // Revenue and impact come from the same endpoint as Overview, so the two pages agree.
  const summary = await apiRequest("/api/summary");
  const costs = new Map(state.products.map((product) => [product.id, product.cost_price]));
  const days = new Map();
  const products = new Map();
  let sales = 0, gst = 0, cogs = 0;
  for (const invoice of state.invoices.slice().reverse()) {
    const day = new Date(invoice.created_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
    const total = days.get(day) || { sales: 0, profit: 0 };
    gst += invoice.gst;
    for (const item of invoice.items) {
      const amount = item.quantity * item.unit_price - item.discount;
      const cost = item.quantity * (costs.get(item.product_id) || 0);
      sales += amount; cogs += cost;
      total.sales += amount; total.profit += amount - cost;
      const row = products.get(item.product_id) || { name: item.product_name, units: 0, sales: 0, profit: 0 };
      row.units += item.quantity; row.sales += amount; row.profit += amount - cost;
      products.set(item.product_id, row);
    }
    days.set(day, total);
  }
  const figures = {
    revenue: currency(summary.revenue), gross: currency(sales - cogs),
    margin: `${sales ? ((sales - cogs) / sales * 100).toFixed(1) : "0.0"}%`,
    impact: currency(summary.potential_impact), sales: currency(sales), gst: currency(gst), cogs: currency(cogs),
    "stock-value": currency(state.products.reduce((sum, product) => sum + product.stock * product.cost_price, 0)),
  };
  Object.entries(figures).forEach(([key, value]) => { byId(`profit-${key}`).textContent = value; });

  const ranked = [...products.values()].sort((a, b) => b.sales - a.sales);
  byId("profit-top-products").innerHTML = ranked.slice(0, 5).map((row) =>
    `<tr><td>${escapeHtml(row.name)}</td><td>${row.units}</td><td>${currency(row.sales)}</td><td>${currency(row.profit)}</td></tr>`).join("")
    || `<tr><td colspan="4">No invoices yet.</td></tr>`;

  if (typeof Chart === "undefined") return;
  state.profitCharts.forEach((chart) => chart.destroy());
  state.profitCharts = [];
  const colors = ["#B6FF3B", "#8B7CF6", "#e9b15d", "#e17b70", "#6fb6d9", "#9aa9c3"];
  const legend = { position: "bottom", labels: { usePointStyle: true, boxWidth: 7, color: "#9aa6b5", font: { size: 10 } } };
  const money = { callbacks: { label: (c) => `${c.dataset.label || c.label}: ${currency(c.raw)}` } };
  const axes = { x: { grid: { display: false }, ticks: { color: "#9aa6b5" } }, y: { beginAtZero: true, grid: { color: "rgba(154,166,181,.15)" }, ticks: { color: "#9aa6b5", callback: (v) => `₹${v.toLocaleString("en-IN")}` } } };
  const add = (id, type, data, options = {}) => state.profitCharts.push(new Chart(byId(id), { type, data, options: { responsive: true, maintainAspectRatio: false, ...options, plugins: { legend, tooltip: money, ...options.plugins } } }));
  const doughnut = (id, entries) => add(id, "doughnut", { labels: entries.map((e) => e[0]), datasets: [{ data: entries.map((e) => e[1]), backgroundColor: colors, borderWidth: 0 }] }, { cutout: "66%" });

  add("profit-daily-chart", "bar", { labels: [...days.keys()], datasets: [
    { label: "Sales", data: [...days.values()].map((d) => d.sales), backgroundColor: colors[0] },
    { label: "Gross profit", data: [...days.values()].map((d) => d.profit), backgroundColor: colors[1] },
  ] }, { scales: axes });
  add("profit-finance-chart", "bar", { labels: ["Sales", "Cost of goods", "Gross profit"], datasets: [{ label: "Amount", data: [sales, cogs, sales - cogs], backgroundColor: [colors[0], colors[5], colors[1]] }] }, { scales: axes, plugins: { legend: { display: false } } });
  const rest = ranked.slice(5).reduce((sum, row) => sum + row.sales, 0);
  doughnut("profit-product-chart", [...ranked.slice(0, 5).map((row) => [row.name, row.sales]), ...(rest ? [["Other", rest]] : [])]);
  const impact = new Map();
  state.lossCases.filter((item) => !["Dismissed", "Resolved", "Approved"].includes(item.status))
    .forEach((item) => impact.set(item.category, (impact.get(item.category) || 0) + item.potential_impact));
  doughnut("profit-loss-chart", [...impact]);
}

function renderInventory(searchText = byId("product-search")?.value || "") {
  const filtered = state.products.filter((product) => `${product.name} ${product.sku} ${product.category}`.toLowerCase().includes(searchText.toLowerCase()));
  byId("products-table").innerHTML = filtered.length ? filtered.map((product) => {
    const low = product.stock <= product.reorder_level;
    return `<tr><td><strong class="invoice-name">${escapeHtml(product.name)}</strong></td><td>${escapeHtml(product.sku)}</td><td>${escapeHtml(product.category)}</td><td>${currency(product.cost_price)}</td><td>${currency(product.selling_price)}</td><td class="stock-cell">${product.stock}</td><td><span class="status-pill ${low ? "status-low" : "status-good"}">${low ? "Low stock" : "In stock"}</span></td><td><div class="row-actions"><button class="small-action" data-edit-product="${product.id}">Edit</button><button class="small-action delete" data-delete-product="${product.id}">Delete</button></div></td></tr>`;
  }).join("") : `<tr><td colspan="8">No products match your search.</td></tr>`;
}
function renderBillingProducts(searchText = byId("billing-search")?.value || "") {
  const filtered = state.products.filter((product) => product.stock > 0 && `${product.name} ${product.sku}`.toLowerCase().includes(searchText.toLowerCase()));
  byId("billing-product-list").innerHTML = filtered.map((product) => `
    <button class="pick-product" data-add-cart="${product.id}"><span><strong>${escapeHtml(product.name)}</strong><small>${product.stock} in stock · ${escapeHtml(product.sku)}</small></span><span class="pick-price">${currency(product.selling_price)}</span></button>`).join("") || emptyMessage("No available products", "Products with available stock will appear here.");
}
function renderInvoiceHistory() {
  byId("invoice-history").innerHTML = state.invoices.length ? state.invoices.map((invoice) => `
    <tr><td class="invoice-name">${escapeHtml(invoice.invoice_number)}</td><td>${invoice.items?.reduce((total, item) => total + item.quantity, 0) || 0}</td><td>${currency(invoice.subtotal)}</td><td>${currency(invoice.discount)}</td><td>${currency(invoice.gst)}</td><td><strong>${currency(invoice.total)}</strong></td><td>${dateTime(invoice.created_at)}</td></tr>`).join("") : `<tr><td colspan="7">Invoices will appear after you generate a bill.</td></tr>`;
}

function renderCart() {
  const cartItems = [...state.cart.values()];
  const subtotal = cartItems.reduce((sum, item) => sum + item.product.selling_price * item.quantity, 0);
  const discountPercent = Number(byId("discount-input")?.value || 0);
  const discount = subtotal * discountPercent / 100;
  const gst = (subtotal - discount) * Number(state.policies.gst_percent || 0) / 100;
  const total = subtotal - discount + gst;
  byId("cart-count").textContent = `${cartItems.reduce((sum, item) => sum + item.quantity, 0)} item${cartItems.length === 1 ? "" : "s"}`;
  byId("cart-subtotal").textContent = currency(subtotal);
  byId("cart-discount").textContent = currency(discount);
  byId("cart-gst").textContent = currency(gst);
  byId("cart-total").textContent = currency(total);
  byId("cart-items").innerHTML = cartItems.length ? cartItems.map((item) => `
    <div class="cart-line"><div class="cart-line-main"><strong>${escapeHtml(item.product.name)}</strong><small>${currency(item.product.selling_price)} each</small></div><div class="quantity-control"><button data-cart-qty="${item.product.id}" data-delta="-1">−</button><span>${item.quantity}</span><button data-cart-qty="${item.product.id}" data-delta="1">+</button></div></div>`).join("") : `<p class="metric-foot">Add products to start an invoice.</p>`;
}

function renderLossCases(filter = state.activeLossFilter) {
  const open = state.lossCases.filter((item) => !["Dismissed", "Resolved", "Approved"].includes(item.status));
  const potentialImpact = open.reduce((sum, item) => sum + item.potential_impact, 0);
  const bySeverity = open.filter((item) => item.severity === "High" || item.severity === "Critical").length;
  byId("case-summary").textContent = `${open.length} case${open.length === 1 ? "" : "s"} to review`;
  byId("loss-metrics").innerHTML = `<div class="loss-metric"><span>Open review cases</span><strong>${open.length}</strong></div><div class="loss-metric"><span>Estimated potential impact</span><strong>${currency(potentialImpact)}</strong></div><div class="loss-metric"><span>High-priority cases</span><strong>${bySeverity}</strong></div>`;
  const visible = filter === "All" ? state.lossCases : state.lossCases.filter((item) => item.status === filter);
  byId("loss-case-list").innerHTML = visible.length ? visible.map((item) => `
    <article class="loss-case"><div><div class="case-title-row"><strong>${escapeHtml(item.title)}</strong><span class="case-badge ${item.severity.toLowerCase()}">${escapeHtml(item.severity)}</span></div><div class="case-detail">${escapeHtml(item.details)}</div><div class="case-meta"><span class="case-badge">${escapeHtml(item.category)}</span><span class="case-badge">Case #${item.id}</span><span class="case-badge">${dateTime(item.created_at)}</span></div></div><div class="case-impact"><strong>${currency(item.potential_impact)}</strong><small>Potential impact · estimate</small><select aria-label="Update case status" data-case-status="${item.id}"><option ${item.status === "New" ? "selected" : ""}>New</option><option ${item.status === "Under Investigation" ? "selected" : ""}>Under Investigation</option><option ${item.status === "Approved" ? "selected" : ""}>Approved</option><option ${item.status === "Dismissed" ? "selected" : ""}>Dismissed</option><option ${item.status === "Resolved" ? "selected" : ""}>Resolved</option></select></div></article>`).join("") : emptyMessage("No cases here", "There are no cases for this filter.");
}
function renderPolicyForm() {
  byId("max-discount").value = state.policies.max_discount_percent;
  byId("gst-rate").value = state.policies.gst_percent;
}
async function renderAuditLog() {
  const logs = await apiRequest("/api/audit");
  byId("audit-table").innerHTML = logs.length ? logs.map((entry) => `<tr><td><strong>${escapeHtml(entry.action)}</strong></td><td>${escapeHtml(entry.details)}</td><td>${dateTime(entry.created_at)}</td></tr>`).join("") : `<tr><td colspan="3">No audit actions recorded yet.</td></tr>`;
}


function openProductModal(product = null) {
  byId("product-form").reset();
  byId("product-id").value = product?.id || "";
  byId("product-modal-title").textContent = product ? "Edit product" : "Add product";
  byId("product-category").value = product?.category || "General";
  byId("product-reorder").value = product?.reorder_level ?? 5;
  ["name", "sku", "supplier"].forEach((key) => byId(`product-${key}`).value = product?.[key] || "");
  byId("product-cost").value = product?.cost_price ?? "";
  byId("product-price").value = product?.selling_price ?? "";
  byId("product-stock").value = product?.stock ?? "";
  byId("product-modal").classList.remove("hidden");
}
function closeProductModal() { byId("product-modal").classList.add("hidden"); }
function bindProductActions() {
  byId("add-product-btn").addEventListener("click", () => openProductModal());
  byId("close-product-modal").addEventListener("click", closeProductModal);
  byId("cancel-product").addEventListener("click", closeProductModal);
  byId("product-modal").addEventListener("click", (event) => { if (event.target === byId("product-modal")) closeProductModal(); });
  byId("product-search").addEventListener("input", (event) => renderInventory(event.target.value));
  byId("product-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = byId("product-id").value;
    const productData = {
      name: byId("product-name").value.trim(), sku: byId("product-sku").value.trim(),
      category: byId("product-category").value.trim() || "General", supplier: byId("product-supplier").value.trim(),
      cost_price: Number(byId("product-cost").value), selling_price: Number(byId("product-price").value),
      stock: Number(byId("product-stock").value), reorder_level: Number(byId("product-reorder").value),
    };
    try {
      await apiRequest(id ? `/api/products/${id}` : "/api/products", { method: id ? "PUT" : "POST", body: JSON.stringify(productData) });
      closeProductModal(); await loadAppData(); showToast(id ? "Product updated." : "Product added.");
    } catch (error) { showToast(error.message); }
  });
  byId("products-table").addEventListener("click", async (event) => {
    const editButton = event.target.closest("[data-edit-product]");
    const deleteButton = event.target.closest("[data-delete-product]");
    if (editButton) openProductModal(state.products.find((item) => item.id === Number(editButton.dataset.editProduct)));
    if (deleteButton) {
      const id = Number(deleteButton.dataset.deleteProduct);
      const product = state.products.find((item) => item.id === id);
      if (!window.confirm(`Delete ${product?.name}?`)) return;
      try { await apiRequest(`/api/products/${id}`, { method: "DELETE" }); await loadAppData(); showToast("Product deleted."); }
      catch (error) { showToast(error.message); }
    }
  });
  byId("export-products").addEventListener("click", () => downloadCsv("products.csv", ["name", "sku", "category", "cost_price", "selling_price", "stock", "reorder_level", "supplier"], state.products));
}
function downloadCsv(filename, columns, rows) {
  const escapeCell = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const csvText = [columns.join(","), ...rows.map((row) => columns.map((column) => escapeCell(row[column])).join(","))].join("\r\n");
  const blob = new Blob([csvText], { type: "text/csv;charset=utf-8" });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = downloadUrl; link.download = filename; link.click(); URL.revokeObjectURL(downloadUrl);
}

function bindBillingActions() {
  byId("billing-search").addEventListener("input", (event) => renderBillingProducts(event.target.value));
  byId("billing-product-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-add-cart]"); if (!button) return;
    const product = state.products.find((item) => item.id === Number(button.dataset.addCart)); if (!product) return;
    const existing = state.cart.get(product.id);
    if ((existing?.quantity || 0) >= product.stock) return showToast("Cart quantity cannot exceed available stock.");
    state.cart.set(product.id, { product, quantity: (existing?.quantity || 0) + 1 }); renderCart();
  });
  byId("cart-items").addEventListener("click", (event) => {
    const button = event.target.closest("[data-cart-qty]"); if (!button) return;
    const id = Number(button.dataset.cartQty); const delta = Number(button.dataset.delta);
    const item = state.cart.get(id); if (!item) return;
    const next = item.quantity + delta;
    if (next <= 0) state.cart.delete(id);
    else if (next > item.product.stock) showToast("Cart quantity cannot exceed available stock.");
    else state.cart.set(id, { ...item, quantity: next });
    renderCart();
  });
  byId("discount-input").addEventListener("input", renderCart);
  byId("clear-cart").addEventListener("click", () => { state.cart.clear(); renderCart(); });
  byId("generate-invoice").addEventListener("click", async () => {
    if (!state.cart.size) return showToast("Add at least one product first.");
    const discount = Number(byId("discount-input").value || 0);
    try {
      // Re-fetch products from the active tenant immediately before billing.
      // This prevents a stale cart/product ID from causing a backend 404.
      const latestProducts = await apiRequest("/api/products");
      const latestById = new Map(latestProducts.map((product) => [Number(product.id), product]));
      const missingItems = [...state.cart.values()].filter((item) => !latestById.has(Number(item.product.id)));
      if (missingItems.length) {
        showToast(`Cannot generate invoice: ${missingItems.map((item) => item.product.name).join(", ")} no longer exists in this store. Remove it and add the current product again.`);
        state.products = latestProducts;
        renderBillingProducts();
        return;
      }
      for (const item of state.cart.values()) {
        const currentProduct = latestById.get(Number(item.product.id));
        if (currentProduct.stock < item.quantity) {
          showToast(`Not enough stock for ${currentProduct.name}. Available: ${currentProduct.stock}.`);
          return;
        }
        item.product = currentProduct;
      }
      state.products = latestProducts;
      const invoice = await apiRequest("/api/invoices", { method: "POST", body: JSON.stringify({ items: [...state.cart.values()].map((item) => ({ product_id: Number(item.product.id), quantity: item.quantity })), discount_percent: discount }) });
      state.cart.clear(); byId("discount-input").value = 0; await loadAppData(); showToast(`Invoice generated: ${invoice.invoice_number}${discount > state.policies.max_discount_percent ? ". Discount is above the limit, so it was flagged for review." : ""}`);
    } catch (error) { showToast(error.message); }
  });
  const exportInvoiceHistory = async (event) => {
    const button = event.currentTarget;
    if (button) button.disabled = true;
    try {
      const response = await apiRequest("/api/reports/invoices.csv");
      const blob = await response.blob();
      const downloadUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = downloadUrl; link.download = "inventrack-invoices.csv";
      document.body.appendChild(link); link.click(); link.remove();
      URL.revokeObjectURL(downloadUrl);
      showToast("Invoice history exported.");
    } catch (error) { showToast(error.message); }
    finally { if (button) button.disabled = false; }
  };
  byId("export-invoices").addEventListener("click", exportInvoiceHistory);
  byId("export-invoices-report")?.addEventListener("click", exportInvoiceHistory);
  byId("export-cases-report").addEventListener("click", async () => {
    try {
      // A plain link can't send the sign-in token, so fetch the file and save it.
      const blob = await (await apiRequest("/api/reports/cases.csv")).blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = "inventrack-loss-cases.csv";
      document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    } catch (error) { showToast(error.message); }
  });
  byId("import-products").addEventListener("click", () => byId("products-csv-file").click());
  byId("products-csv-file").addEventListener("change", async (event) => {
    const file = event.target.files?.[0]; if (!file) return;
    const form = new FormData(); form.append("file", file);
    try {
      const response = await fetch("/api/products/import-csv", { method: "POST", headers: getAuthToken() ? { Authorization: `Bearer ${getAuthToken()}` } : {}, body: form });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail || "CSV import failed");
      await loadAppData(); showToast(`${result.message}${result.duplicate_skus?.length ? ` ${result.duplicate_skus.length} duplicate SKU(s) skipped.` : ""}`);
    } catch (error) { showToast(error.message); }
    finally { event.target.value = ""; }
  });
}
function bindLossActions() {
  document.querySelectorAll(".filter-tab").forEach((button) => button.addEventListener("click", () => {
    state.activeLossFilter = button.dataset.filter;
    document.querySelectorAll(".filter-tab").forEach((tab) => tab.classList.toggle("selected", tab === button));
    renderLossCases(state.activeLossFilter);
  }));
  byId("loss-case-list").addEventListener("change", async (event) => {
    const select = event.target.closest("[data-case-status]"); if (!select) return;
    try { await apiRequest(`/api/loss-cases/${select.dataset.caseStatus}`, { method: "PATCH", body: JSON.stringify({ status: select.value }) }); await loadAppData(); showToast("Case status updated."); }
    catch (error) { showToast(error.message); }
  });
}
function bindAnalysis() {
  byId("load-profit-report")?.addEventListener("click", async () => {
    const target = byId("profit-report-result"); target.textContent = "Loading...";
    try { const data = await apiRequest("/api/analytics/profit"); target.innerHTML = `<p><strong>Gross sales:</strong> ${currency(data.gross_sales)}<br><strong>Cost of goods:</strong> ${currency(data.cost_of_goods)}<br><strong>Gross profit:</strong> ${currency(data.gross_profit)}<br><small>${escapeHtml(data.note)}</small></p>`; }
    catch (error) { target.textContent = error.message; }
  });
  byId("run-analysis").addEventListener("click", async () => {
    const button = byId("run-analysis"); button.disabled = true; button.textContent = "Analyzing...";
    try {
      const result = await apiRequest("/api/ml/analyze", { method: "POST" });
      const flagged = result.results.filter((row) => row.is_anomaly || row.rule_flags?.length);
      const summary = result.summary || {};
      const recommendationHtml = (result.recommendations || []).map((item) => `
        <article class="ml-result"><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.evidence)}<br><b>Suggested action:</b> ${escapeHtml(item.action)}</small></div><div class="score">${escapeHtml(item.priority)}</div></article>`).join("");
      const transactionHtml = result.results.map((row) => `
        <article class="ml-result"><div><strong>${escapeHtml(row.transaction)} · ${row.is_anomaly ? "Model anomaly" : "No model anomaly"}</strong><small>Sales ${currency(row.amount)} · ${row.item_count} item(s) · Discount ${Number(row.discount_percent).toFixed(1)}% · Gross profit ${currency(row.gross_profit)}<br>${escapeHtml((row.rule_flags || []).join("; ") || row.note || "No financial rule triggered.")}</small></div><div class="score">${row.is_anomaly || row.rule_flags?.length ? "Review" : "Normal"}</div></article>`).join("");
      byId("ml-results").innerHTML = `<div class="notice-box">Source: ${escapeHtml(result.mode)}. ${result.model_ran ? "Isolation Forest ran on recorded invoices." : `Only ${result.available_transactions} invoice line(s) are available; Isolation Forest needs at least ${result.required_transactions}. Financial and inventory rules still ran.`} No synthetic data is included.</div>
        <div class="loss-metrics"><div class="loss-metric"><span>Invoices flagged for review</span><strong>${summary.flagged_transactions || 0}</strong></div><div class="loss-metric"><span>Estimated below-cost loss</span><strong>${currency(summary.estimated_below_cost_loss)}</strong></div><div class="loss-metric"><span>Products needing review</span><strong>${summary.products_needing_review || 0}</strong></div></div>
        <h3>Recommended actions (${(result.recommendations || []).length})</h3>${recommendationHtml || emptyMessage("No recommendations", "No pricing, stock or invoice exceptions were found in the current data.")}
        <h3>Invoice anomaly results (${result.results.length})</h3>${transactionHtml || emptyMessage("No recorded invoices", "Generate invoices to build an analysis history. Product pricing and stock checks are still included.")}
        <p class="analytics-footnote">${escapeHtml(result.disclaimer || "Anomaly signals require human review; they are not proof of fraud.")}</p>`;
      showToast(`Analysis complete. ${flagged.length} invoice(s) need review.`);
    } catch (error) { showToast(error.message); }
    finally { button.disabled = false; button.textContent = "▶ Run loss analysis"; }
  });
}
function bindAssistant() {
  const form = byId("assistant-form");
  const questionInput = byId("assistant-question");
  const voiceButton = byId("voice-input-btn");
  const voiceStatus = byId("voice-status");
  const voiceReply = byId("voice-reply");
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let listening = false;
  const conversation = [];

  const speakAnswer = (message) => {
    if (!voiceReply?.checked || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(String(message).slice(0, 1400));
    utterance.lang = "en-IN";
    utterance.rate = 1;
    const voices = window.speechSynthesis.getVoices();
    utterance.voice = voices.find((voice) => voice.lang?.toLowerCase() === "en-in")
      || voices.find((voice) => voice.lang?.toLowerCase().startsWith("en"))
      || null;
    utterance.onstart = () => { if (voiceStatus) voiceStatus.textContent = "Speaking answer…"; };
    utterance.onend = () => { if (voiceStatus && !listening) voiceStatus.textContent = "Voice ready · English (India)"; };
    window.speechSynthesis.speak(utterance);
  };

  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => {
      listening = true;
      voiceButton.textContent = "■ Stop listening";
      voiceButton.classList.add("listening");
      voiceStatus.textContent = "Listening… Speak now";
    };
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim();
      if (transcript) {
        questionInput.value = transcript;
        voiceStatus.textContent = `Heard: “${transcript}” · Sending…`;
        form.requestSubmit();
      }
    };
    recognition.onerror = (event) => {
      const message = event.error === "not-allowed" ? "Microphone permission was blocked. Allow it in browser settings."
        : event.error === "no-speech" ? "No speech detected. Tap Speak and try again."
        : `Voice input error: ${event.error}`;
      voiceStatus.textContent = message;
    };
    recognition.onend = () => {
      listening = false;
      voiceButton.textContent = "🎙 Speak";
      voiceButton.classList.remove("listening");
      if (voiceStatus && !window.speechSynthesis?.speaking) voiceStatus.textContent = "Voice ready · English (India)";
    };
    voiceButton.addEventListener("click", () => {
      if (listening) recognition.stop();
      else {
        try { window.speechSynthesis?.cancel(); recognition.start(); }
        catch { voiceStatus.textContent = "Voice input is already active. Please wait."; }
      }
    });
  } else {
    voiceButton.disabled = true;
    voiceButton.title = "Speech recognition is not supported in this browser. Try Google Chrome.";
    voiceStatus.textContent = "Voice input needs a supported browser (Chrome recommended).";
  }

  document.querySelectorAll("[data-question]").forEach((button) => button.addEventListener("click", () => { questionInput.value = button.dataset.question; form.requestSubmit(); }));
  form.addEventListener("submit", async (event) => {
    event.preventDefault(); const question = questionInput.value.trim(); if (!question) return;
    addChatMessage(question, "user"); questionInput.value = "";
    conversation.push({ role: "user", content: question });
    try {
      const result = await apiRequest("/api/assistant", { method: "POST", body: JSON.stringify({ question, history: conversation.slice(-10, -1) }) });
      addChatMessage(result.answer, "bot");
      conversation.push({ role: "assistant", content: result.answer });
      if (conversation.length > 12) conversation.splice(0, conversation.length - 12);
      speakAnswer(result.answer);
    } catch (error) {
      const message = `I couldn't load that response: ${error.message}`;
      addChatMessage(message, "bot");
      speakAnswer(message);
    }
  });
}
function addChatMessage(message, role) {
  const container = byId("chat-messages");
  const item = document.createElement("div"); item.className = `chat-message ${role}`;
  const avatar = document.createElement("span"); avatar.className = "chat-badge"; avatar.textContent = role === "bot" ? "I" : "SM";
  const bubble = document.createElement("div"); bubble.className = "chat-bubble"; bubble.textContent = message;
  item.append(avatar, bubble); container.append(item); container.scrollTop = container.scrollHeight;
}
function bindPolicies() {
  byId("policy-form").addEventListener("submit", async (event) => {
    event.preventDefault(); const policy = { max_discount_percent: Number(byId("max-discount").value), gst_percent: Number(byId("gst-rate").value) };
    try { await apiRequest("/api/policies", { method: "PUT", body: JSON.stringify(policy) }); state.policies = policy; renderCart(); showToast("Policies saved."); }
    catch (error) { showToast(error.message); }
  });
}
function bindAll() {
  const accountButton=document.querySelector(".top-avatar");
  if(accountButton){accountButton.title="Sign out";accountButton.textContent="SM";accountButton.addEventListener("click",()=>{if(confirm("Sign out of InvenTrack?")){sessionStorage.removeItem("inventrack_token");sessionStorage.removeItem("inventrack_user");location.reload();}});}
  bindNavigation(); bindProductActions(); bindBillingActions(); bindLossActions(); bindAnalysis(); bindAssistant(); bindPolicies();
}
async function start() {
  const account=getAuthUser();
  if(account){const profile=document.querySelector(".profile-row");if(profile){const strong=profile.querySelector("strong");const small=profile.querySelector("small");if(strong)strong.textContent=account.store_name;if(small)small.textContent=account.email;}const demo=document.querySelector(".demo-pill");if(demo)demo.textContent="PRIVATE WORKSPACE";}
  if (account) {
    // Signed-in stores see their own data, so drop the sample-store labels.
    const store = document.querySelector(".store-switch");
    if (store) { store.querySelector("strong").textContent = account.store_name; store.querySelector(".store-avatar").textContent = account.store_name.charAt(0).toUpperCase(); }
    document.querySelector(".overview-demo-note")?.remove();
  }
  window.addEventListener("inventrack:auth-expired", () => location.reload(), { once: true });
  bindAll();
  try { await loadAppData(); }
  catch (error) { const page=document.querySelector(".page-content"); if(page) page.innerHTML = `<div class="panel"><h2>Could not load InvenTrack</h2><p>${escapeHtml(error.message)}</p><p>Ensure the FastAPI server is running, then refresh this page.</p></div>`; }
}
function renderAuthScreen(){
  document.body.innerHTML = `<main class="auth-shell"><section class="auth-card"><div class="brand-mark">IT</div><p class="eyebrow">INVENTORY | BILLING | INSIGHTS</p><h1>Welcome to InvenTrack</h1><p class="muted">Sign in to your store workspace or create a new account.</p><div class="auth-tabs"><button id="loginTab" class="active" type="button">Sign in</button><button id="registerTab" type="button">Create account</button></div><form id="authForm"><label class="store-field">Store name <input name="store_name" maxlength="120" placeholder="Your store name" /></label><label>Email <input name="email" type="email" required autocomplete="email" /></label><label>Password <input name="password" type="password" minlength="8" required autocomplete="current-password" /></label><button class="primary-btn" type="submit">Sign in</button><p id="authError" class="auth-error"></p></form><small>Every account has a separate store database. Passwords are securely hashed.</small></section></main>`;
  let mode="login"; const form=document.getElementById("authForm");
  const setMode=(next)=>{mode=next;form.querySelector(".store-field").style.display=mode==="register"?"grid":"none";form.elements.store_name.required=mode==="register";form.querySelector("button[type=submit]").textContent=mode==="register"?"Create store account":"Sign in";document.getElementById("loginTab").classList.toggle("active",mode==="login");document.getElementById("registerTab").classList.toggle("active",mode==="register");form.elements.password.autocomplete=mode==="register"?"new-password":"current-password";};
  document.getElementById("loginTab").onclick=()=>setMode("login");document.getElementById("registerTab").onclick=()=>setMode("register");setMode("login");
  form.onsubmit=async(e)=>{e.preventDefault();const button=form.querySelector("button[type=submit]");button.disabled=true;document.getElementById("authError").textContent="";const data=Object.fromEntries(new FormData(form));try{const result=await apiRequest(`/api/auth/${mode}`,{method:"POST",body:JSON.stringify(data)});saveAuthSession(result);location.reload();}catch(err){document.getElementById("authError").textContent=err.message;}finally{button.disabled=false;}};
}
if(!getAuthToken()) renderAuthScreen(); else start();

