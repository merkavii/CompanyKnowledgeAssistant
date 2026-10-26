from fpdf import FPDF

# ۱. ساخت فایل متنی برای تست نقش DevOps
txt_content = """Company IT Security Guidelines 2026
-----------------------------------
1. The production database server IP is 192.168.1.100.
2. The root password for the main Linux server is 'SuperSecretRoot2026!'.
3. Only DevOps engineers are allowed to restart the main server.
"""
with open("it_security.txt", "w", encoding="utf-8") as f:
    f.write(txt_content)
print("✅ فایل it_security.txt با موفقیت ساخته شد.")

# ۲. ساخت فایل PDF برای تست نقش Employee
pdf = FPDF()
pdf.add_page()
pdf.set_font("Arial", size=12)
pdf_lines = [
    "Company HR Policy - Leave and Remote Work 2026",
    "----------------------------------------------",
    "1. Remote Work: Employees can work remotely up to 3 days a week.",
    "2. Paid Time Off (PTO): Every employee has 25 days of paid leave per year.",
    "3. Home Office Budget: Employees have a $500 annual budget."
]

for line in pdf_lines:
    pdf.cell(200, 10, txt=line, ln=True)

pdf.output("hr_policy.pdf")
print("✅ فایل hr_policy.pdf با موفقیت ساخته شد.")