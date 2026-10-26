import streamlit as st
import requests

# تنظیمات صفحه
st.set_page_config(
    page_title="Company Knowledge Assistant",
    page_icon="🤖",
    layout="wide"
)

API_URL = "http://127.0.0.1:8000"

st.title("🏢 Company Knowledge Assistant")
st.markdown("سامانه هوشمند مدیریت دانش سازمان با قابلیت کنترل دسترسی (RBAC) و استناد به منابع")

# پنل کناری (Sidebar) برای تنظیمات و آپلود فایل
with st.sidebar:
    st.header("⚙️ تنظیمات و امنیت (RBAC)")
    selected_role = st.selectbox(
        "نقش کاربری خود را انتخاب کنید:",
        ["employee", "manager", "devops"],
        index=0
    )
    
    st.divider()
    st.header("📄 مدیریت و آپلود اسناد")
    uploaded_file = st.file_uploader("آپلود فایل (PDF یا TXT)", type=["pdf", "txt"])
    allowed_roles_input = st.text_input("نقش‌های مجاز دسترسی (با کاما جدا کنید)", value="employee,manager")
    
    if st.button("آپلود و ایندکس در سیستم"):
        if uploaded_file is not None:
            files = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
            data = {"allowed_roles": allowed_roles_input}
            try:
                with st.spinner("در حال پردازش و برداری‌سازی سند..."):
                    response = requests.post(f"{API_URL}/ingest", files=files, data=data)
                if response.status_code == 200:
                    res_json = response.json()
                    st.success(f"سند `{res_json['filename']}` با موفقیت ایندکس شد! ({res_json['chunks_created']} تکه)")
                else:
                    st.error(f"خطا: {response.json().get('detail', 'خطای ناشناخته')}")
            except Exception as e:
                st.error(f"خطا در اتصال به سرور FastAPI: {e}")
        else:
            st.warning("لطفاً ابتدا یک فایل انتخاب کنید.")

# بخش اصلی چت
if "messages" not in st.session_state:
    st.session_state.messages = []

# نمایش تاریخچه پیام‌ها
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# دریافت ورودی از کاربر
if query := st.chat_input("سؤال خود را درباره‌ی قوانین شرکت یا مستندات بپرسید..."):
    st.session_state.messages.append({"role": "user", "content": query})
    with st.chat_message("user"):
        st.markdown(query)

    with st.chat_message("assistant"):
        with st.spinner("در حال جست‌وجو و تولید پاسخ..."):
            try:
                payload = {
                    "query": query,
                    "user_roles": [selected_role],
                    "top_k": 2
                }
                response = requests.post(f"{API_URL}/ask", json=payload)
                if response.status_code == 200:
                    res_data = response.json()
                    answer = res_data.get("answer", "پاسخی یافت نشد.")
                    sources = res_data.get("sources", [])
                    
                    full_response = answer
                    if sources:
                        sources_str = ", ".join(sources)
                        full_response += f"\n\n**منابع (Citations):** `{sources_str}`"
                        
                    st.markdown(full_response)
                    st.session_state.messages.append({"role": "assistant", "content": full_response})
                else:
                    err_msg = f"خطا از سرور: {response.json().get('detail', 'خطای داخلی')}"
                    st.error(err_msg)
                    st.session_state.messages.append({"role": "assistant", "content": err_msg})
            except Exception as e:
                err_msg = f"اتصال به بک‌اند برقرار نشد: {e}. آیا سرور FastAPI روشن است؟"
                st.error(err_msg)
                st.session_state.messages.append({"role": "assistant", "content": err_msg})
                
                
            # streamlit run app_ui.py
            # python -m uvicorn src.api.main:app --reload