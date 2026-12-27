from pathlib import Path
import re
p=Path(r"C:\Users\Sujoy Maiti\OneDrive\Desktop\PBL\Inventrack1\inventrack\frontend\assets\js\app.js")
s=p.read_text(encoding="utf-8")
s=re.sub(r'<div class="empty-state"><span>.*?</span>', '<div class="empty-state"><span>i</span>', s)
s=re.sub(r'icon: ".*?", style:', 'icon: "!", style:', s)
s=re.sub(r'in stock .*? \$\{escapeHtml\(product\.sku\)\}', 'in stock · ${escapeHtml(product.sku)}', s)
s=re.sub(r'(data-delta="-1">).*?(</button>)', r'\1−\2', s)
s=re.sub(r'Potential impact .*? estimate', 'Potential impact · estimate', s)
s=re.sub(r'textContent = "Loading.*?";', 'textContent = "Loading...";', s)
s=re.sub(r'button\.textContent = "Analyzing.*?";', 'button.textContent = "Analyzing...";', s)
s=re.sub(r'accountButton\.textContent=".*?";', 'accountButton.textContent="SM";', s)
s=re.sub(r'INVENTORY .*? INSIGHTS', 'INVENTORY | BILLING | INSIGHTS', s)
# Align chart palette with the lime primary and violet accent.
s=s.replace("#5d79e9", "#B6FF3B").replace("rgba(93,121,233,.12)", "rgba(182,255,59,.12)").replace("rgba(93,121,233,.10)", "rgba(182,255,59,.10)")
s=s.replace("#32a88a", "#8B7CF6").replace("#9a82dc", "#8B7CF6")
p.write_text(s,encoding="utf-8")
print("Updated UI text and chart colors. Remaining replacement characters:",s.count("\ufffd"))
