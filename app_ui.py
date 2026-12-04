import streamlit as st
import requests

# تنظیمات صفحه
st.set_page_config(
    page_title="Company Knowledge Assistant",
    page_icon="🤖",
    layout="wide"
)

API_URL = "http://127.0.0.1:8000"
IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif")
SUPPORTED_FILE_TYPES = ["pdf", "txt", *IMAGE_EXTENSIONS]


def ingest_uploaded_file(uploaded_file, allowed_roles: str):
    """Upload a document or image to the FastAPI /ingest endpoint."""
    mime_type = uploaded_file.type or "application/octet-stream"
    files = {"file": (uploaded_file.name, uploaded_file.getvalue(), mime_type)}
    data = {"allowed_roles": allowed_roles}
    return requests.post(f"{API_URL}/ingest", files=files, data=data)


def is_image_file(filename: str) -> bool:
    return filename.lower().endswith(tuple(f".{ext}" for ext in IMAGE_EXTENSIONS))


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
    st.header("📄 مدیریت و آپلود اسناد و تصاویر")
    uploaded_file = st.file_uploader(
        "آپلود فایل (PDF، TXT یا تصویر)",
        type=SUPPORTED_FILE_TYPES
    )
    if uploaded_file is not None and is_image_file(uploaded_file.name):
        st.image(uploaded_file, caption=uploaded_file.name, width="stretch")

    allowed_roles_input = st.text_input(
        "نقش‌های مجاز دسترسی (با کاما جدا کنید)",
        value="employee,manager"
    )

    if st.button("آپلود و ایندکس در سیستم"):
        if uploaded_file is not None:
            try:
                with st.spinner("در حال پردازش و برداری‌سازی فایل..."):
                    response = ingest_uploaded_file(uploaded_file, allowed_roles_input)
                if response.status_code == 200:
                    res_json = response.json()
                    st.success(
                        f"فایل `{res_json['filename']}` با موفقیت ایندکس شد! "
                        f"({res_json['chunks_created']} تکه)"
                    )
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

# دریافت ورودی متنی و فایل (PDF / TXT / تصویر) از کاربر
if prompt := st.chat_input(
    "سؤال خود را بپرسید یا فایل PDF / تصویر پیوست کنید...",
    accept_file="multiple",
    file_type=SUPPORTED_FILE_TYPES
):
    query = (prompt.text or "").strip()
    attached_files = prompt.files or []

    user_display_parts = []
    if attached_files:
        file_names = ", ".join(f"`{f.name}`" for f in attached_files)
        user_display_parts.append(f"📎 فایل‌های پیوست‌شده: {file_names}")
    if query:
        user_display_parts.append(query)
    user_display = "\n\n".join(user_display_parts) or "فایل آپلود شد."

    st.session_state.messages.append({"role": "user", "content": user_display})
    with st.chat_message("user"):
        st.markdown(user_display)
        for attached in attached_files:
            if is_image_file(attached.name):
                st.image(attached, caption=attached.name, width=280)

    with st.chat_message("assistant"):
        ingest_messages = []
        ingest_succeeded = 0

        if attached_files:
            roles_set = {r.strip() for r in allowed_roles_input.split(",") if r.strip()}
            roles_set.add(selected_role)
            effective_roles = ",".join(sorted(roles_set))

            with st.spinner("در حال پردازش و ایندکس فایل‌های پیوست‌شده..."):
                for attached in attached_files:
                    try:
                        resp = ingest_uploaded_file(attached, effective_roles)
                        if resp.status_code == 200:
                            res_json = resp.json()
                            ingest_succeeded += 1
                            ingest_messages.append(
                                f"✅ `{res_json['filename']}` پردازش و ذخیره شد "
                                f"({res_json['chunks_created']} تکه)."
                            )
                        else:
                            detail = resp.json().get("detail", "خطای ناشناخته")
                            ingest_messages.append(f"❌ خطا در `{attached.name}`: {detail}")
                    except Exception as e:
                        ingest_messages.append(f"❌ خطا در اتصال برای `{attached.name}`: {e}")

        response_sections = list(ingest_messages)

        if query and (not attached_files or ingest_succeeded > 0):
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

                        answer_block = answer
                        if sources:
                            sources_str = ", ".join(sources)
                            answer_block += f"\n\n**منابع (Citations):** `{sources_str}`"
                        response_sections.append(answer_block)
                    else:
                        err_msg = f"خطا از سرور: {response.json().get('detail', 'خطای داخلی')}"
                        response_sections.append(err_msg)
                except Exception as e:
                    err_msg = f"اتصال به بک‌اند برقرار نشد: {e}. آیا سرور FastAPI روشن است؟"
                    response_sections.append(err_msg)

        full_response = "\n\n".join(response_sections) if response_sections else "فایلی دریافت نشد."
        st.markdown(full_response)
        st.session_state.messages.append({"role": "assistant", "content": full_response})


# streamlit run app_ui.py
# python -m uvicorn src.api.main:app --reload
